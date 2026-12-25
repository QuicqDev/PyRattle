"""Check Rattle sources and fixtures without requiring a Rattle compiler."""

import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BRIDGE = Path(__file__).resolve().parents[1] / "rattle/library/json_bridge"
READER = BRIDGE / "src/reader.rt"
DIALECT = "#![dialect(Rust)]"
ERRORS = {
    "clean_eof": "CleanEof",
    "truncated": "Truncated",
    "invalid_frame": "InvalidFrame",
    "too_large": "TooLarge",
}


def reader_cases():
    for case in json.loads((BRIDGE / "tests/reader_cases.json").read_text("utf-8")):
        chunks = [
            bytes.fromhex(chunk)
            if isinstance(chunk, str)
            else bytes.fromhex(chunk["hex"]) * chunk["repeat"]
            for chunk in case["chunks"]
        ]
        yield case["name"], case["limit"], chunks, case.get("error")


class BoundedReaderTests(unittest.TestCase):
    def test_source(self):
        source = READER.read_text("utf-8")
        self.assertTrue(source.startswith(DIALECT))
        self.assertIn(
            "pub fn read_frame(limit: u32) -> Result<Bytes, ReadError>", source
        )
        self.assertIn("input.read(buffer)", source)
        self.assertIn("frame[used..]", source)
        self.assertIn("used == limit", source)
        self.assertNotIn("read_to_end", source)
        for variant in ERRORS.values():
            self.assertIn(f"ReadError::{variant}", source)

    def test_fixtures(self):
        sizes = set()
        for name, limit, chunks, error in reader_cases():
            with self.subTest(name=name):
                self.assertTrue(all(chunks))
                data = b"".join(chunks)
                sizes.add((limit, len(data)))
                if len(data) > limit:
                    expected = "too_large"
                elif not data:
                    expected = "clean_eof"
                elif not data.endswith(b"\n"):
                    expected = "truncated"
                elif b"\n" in data[:-1] or b"\r" in data[:-2]:
                    expected = "invalid_frame"
                else:
                    expected = None
                self.assertEqual(error, expected)
        self.assertIn((4096, 4096), sizes)
        self.assertIn((4096, 4097), sizes)

    @unittest.skipUnless(shutil.which("rustc"), "optional Rust dialect cross-check")
    def test_read_loop(self):
        # Compile the unchanged reader body as Rust. Each chained slice forces
        # a short read. Verify the exact unread tail after an overflow probe.
        source = READER.read_text("utf-8").removeprefix(DIALECT)
        checks = [
            r"""
            struct FailOnce(Option<io::ErrorKind>);
            impl Read for FailOnce {
                fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
                    match self.0.take() {
                        Some(kind) => Err(kind.into()),
                        None => Ok(0),
                    }
                }
            }
            let interrupt = FailOnce(Some(io::ErrorKind::Interrupted));
            let mut retry = interrupt.chain(&b"1\n"[..]);
            assert_eq!(read_from(&mut retry, 2), Ok(b"1\n".to_vec()));

            let failure = io::ErrorKind::BrokenPipe;
            let mut probe = (&b"1\n"[..]).chain(FailOnce(Some(failure)));
            assert_eq!(read_from(&mut probe, 2), Err(ReadError::Io(failure)));
        """
        ]
        for index, (_, limit, chunks, error) in enumerate(reader_cases()):
            stream = "io::empty()" + "".join(
                f".chain(&{list(chunk)}[..])" for chunk in chunks
            )
            data = b"".join(chunks)
            result = (
                f"Err(ReadError::{ERRORS[error]})" if error else f"Ok(vec!{list(data)})"
            )
            tail = list(data[limit + 1 :])
            checks.append(f"""
                let mut input = {stream};
                assert_eq!(read_from(&mut input, {limit}), {result}, "case {index}");
                assert_eq!(input.bytes().collect::<io::Result<Vec<_>>>().unwrap(), vec!{tail});
            """)
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "reader"
            subprocess.run(
                ["rustc", "--edition=2021", "-", "-o", binary],
                input=source + "fn main() {\n" + "".join(checks) + "}\n",
                text=True,
                check=True,
                timeout=60,
            )
            subprocess.run([binary], check=True, timeout=10)


class NumberToken(str):
    """Keep the original JSON number spelling for comparison."""

    def __new__(cls, token: str):
        if not math.isfinite(float(token)):
            raise ValueError("non-finite number")
        return super().__new__(cls, token)


def scalar_oracle(data: bytes) -> str:
    value = json.loads(
        data.decode("utf-8"),
        parse_float=NumberToken,
        parse_int=NumberToken,
        parse_constant=NumberToken,
    )
    return scalar_expression(value)


def scalar_expression(value):
    if value is None:
        return "Scalar::Null"
    if isinstance(value, bool):
        return f"Scalar::Bool({str(value).lower()})"
    if isinstance(value, NumberToken):
        return f'Scalar::Number("{value}".to_owned())'
    if isinstance(value, str):
        # Strict encoding also rejects isolated UTF-16 surrogates.
        return f"Scalar::String(String::from_utf8(vec!{list(value.encode())}).unwrap())"
    raise ValueError("compound value")


def scalar_cases():
    for case in json.loads((BRIDGE / "tests/scalar_cases.json").read_text("utf-8")):
        if "token" in case:
            yield case["token"].encode(), case.get("tail", "").encode(), True
        elif "invalid_hex" in case:
            yield bytes.fromhex(case["invalid_hex"]), b"", False
        else:
            yield case["invalid"].encode(), b"", False


SCALAR = BRIDGE / "src/scalar.rt"


class ScalarTests(unittest.TestCase):
    def test_source(self):
        source = SCALAR.read_text("utf-8")
        self.assertTrue(source.startswith(DIALECT))
        self.assertIn(
            "pub fn parse_scalar(cursor: &mut Cursor) -> Result<Scalar, ParseError>",
            source,
        )
        self.assertIn("is_finite()", source)
        self.assertNotIn("unsafe", source)

    def test_fixtures(self):
        for data, _, valid in scalar_cases():
            with self.subTest(data=data):
                if valid:
                    scalar_oracle(data)
                else:
                    with self.assertRaises(ValueError):
                        scalar_oracle(data)

    @unittest.skipUnless(shutil.which("rustc"), "optional Rust dialect cross-check")
    def test_parser(self):
        source = SCALAR.read_text("utf-8").removeprefix(DIALECT)
        checks = []
        for index, (data, tail, valid) in enumerate(scalar_cases()):
            checks.append(f"let mut cursor = Cursor::new(&{list(data + tail)});")
            if valid:
                checks.append(f"""
                    assert_eq!(parse_scalar(&mut cursor), Ok({scalar_oracle(data)}), "case {index}");
                    assert_eq!(cursor.remaining, &{list(tail)}, "tail {index}");
                """)
                # No proper prefix of a string or literal is a complete token.
                if data.lstrip()[:1] in (b'"', b"n", b"t", b"f"):
                    checks.append(f"""
                        let full = &{list(data)};
                        for end in 0..full.len() {{
                            assert!(parse_scalar(&mut Cursor::new(&full[..end])).is_err());
                        }}
                    """)
            else:
                checks.append(
                    f'assert!(parse_scalar(&mut cursor).is_err(), "case {index}");'
                )
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "scalar"
            subprocess.run(
                ["rustc", "--edition=2021", "-", "-o", binary],
                input=source + "fn main() {\n" + "\n".join(checks) + "}\n",
                text=True,
                check=True,
                timeout=60,
            )
            subprocess.run([binary], check=True, timeout=10)


VALUE = BRIDGE / "src/value.rt"


def unique_members(pairs):
    members = dict(pairs)
    if len(members) != len(pairs):
        raise ValueError("duplicate decoded key")
    return members


def value_expression(value):
    if isinstance(value, list):
        items = ", ".join(value_expression(item) for item in value)
        return f"Value::Array(vec![{items}])"
    if isinstance(value, dict):
        entries = ", ".join(
            f"(String::from_utf8(vec!{list(key.encode())}).unwrap(), {value_expression(item)})"
            for key, item in value.items()
        )
        return f"Value::Object(std::collections::BTreeMap::from([{entries}]))"
    return f"Value::Scalar({scalar_expression(value)})"


def value_oracle(data):
    return value_expression(
        json.loads(
            data,
            object_pairs_hook=unique_members,
            parse_float=NumberToken,
            parse_int=NumberToken,
            parse_constant=NumberToken,
        )
    )


def value_cases():
    return json.loads((BRIDGE / "tests/value_cases.json").read_text("utf-8"))


class CompoundTests(unittest.TestCase):
    def test_source(self):
        source = VALUE.read_text("utf-8")
        self.assertTrue(source.startswith(DIALECT))
        self.assertIn(
            "pub fn parse_value(cursor: &mut Cursor, depth: u32) -> Result<Value, ParseError>",
            source,
        )
        for call in ("parse_scalar(cursor)", "parse_string(cursor)", "checked_sub(1)"):
            self.assertIn(call, source)
        for forbidden in ("unsafe", ".unwrap(", ".expect(", "panic!("):
            self.assertNotIn(forbidden, source)

    def test_fixtures(self):
        for case in value_cases():
            with self.subTest(case=case):
                if "error" in case:
                    with self.assertRaises(ValueError):
                        value_oracle(case["input"])
                else:
                    value_oracle(case["input"])

    @unittest.skipUnless(shutil.which("rustc"), "optional Rust dialect cross-check")
    def test_parser(self):
        scalar = SCALAR.read_text("utf-8").removeprefix(DIALECT)
        value = VALUE.read_text("utf-8").removeprefix(DIALECT)
        source = f"""
            mod scalar {{ {scalar} }}
            mod value {{ {value} }}
            use scalar::{{Cursor, Scalar}};
            use value::{{parse_value, ParseError, Value}};

            fn parse(input: &str, depth: u32) -> Result<Value, ParseError> {{
                parse_value(&mut Cursor::new(input.as_bytes()), depth)
            }}
            fn main() {{
        """
        checks = []
        for index, case in enumerate(value_cases()):
            data = case["input"].encode()
            tail = case.get("tail", "").encode()
            checks.append(f"let mut cursor = Cursor::new(&{list(data + tail)});")
            if "error" in case:
                checks.append(f"""
                    let error = parse_value(&mut cursor, 0).unwrap_err();
                    assert_eq!(format!("{{:?}}", error).as_bytes(),
                               &{list(case["error"].encode())}, "case {index}");
                """)
            else:
                expected = value_oracle(case["input"])
                checks.append(f"""
                    assert_eq!(parse_value(&mut cursor, 0), Ok({expected}), "case {index}");
                    assert_eq!(cursor.remaining, &{list(tail)}, "tail {index}");
                """)
                if data.lstrip()[:1] in (b"[", b"{"):
                    checks.append(f"""
                    let full: &[u8] = &{list(data)};
                    for end in 0..full.len() {{
                        assert!(parse_value(&mut Cursor::new(&full[..end]), 0).is_err());
                    }}
                """)
        checks.append(r"""
            use ParseError::{DepthLimit, ItemLimit};
            let nested = |n| format!("{}0{}", r#"[{"x":"#.repeat(n), "}]".repeat(n));
            assert!(parse(&nested(32), 0).is_ok());
            assert_eq!(parse(&nested(32), 1), Err(DepthLimit));
            assert_eq!(parse(&"[".repeat(100_000), 0), Err(DepthLimit));
            assert!(parse("[]", 63).is_ok());
            assert_eq!(parse("{}", 64), Err(DepthLimit));
            assert!(parse("0", 64).is_ok());
            assert_eq!(parse("0", u32::MAX), Err(DepthLimit));

            // Each array contributes a member plus its elements to the shared budget.
            let siblings = |n| format!(r#"{{"a":[{}],"b":[{}]}}"#,
                vec!["0"; 511].join(","), vec!["0"; n].join(","));
            assert!(parse(&siblings(511), 0).is_ok());
            assert_eq!(parse(&siblings(512), 0), Err(ItemLimit));
            let object = |n| format!("{{{}}}", (0..n).map(|i| format!(r#""{i}":0"#))
                .collect::<Vec<_>>().join(","));
            assert!(parse(&object(1024), 0).is_ok());
            assert_eq!(parse(&object(1025), 0), Err(ItemLimit));
        }
        """)
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "compound"
            subprocess.run(
                ["rustc", "--edition=2021", "-", "-o", binary],
                input=source + "\n".join(checks),
                text=True,
                check=True,
                timeout=60,
            )
            subprocess.run([binary], check=True, timeout=10)


VALIDATE = BRIDGE / "src/validate.rt"


def validation_cases():
    return json.loads((BRIDGE / "tests/validation_cases.json").read_text("utf-8"))


def validation_error(value, case):
    remaining = case.get("max_items", 1024)
    size = case.get("max_string_bytes", 4096)

    def visit(node, depth):
        nonlocal remaining
        if isinstance(node, (dict, list)):
            if depth >= case.get("max_depth", 64):
                return "depth_limit"
            entries = (
                sorted(node.items()) if isinstance(node, dict) else enumerate(node)
            )
            for key, child in entries:
                if not remaining:
                    return "item_limit"
                remaining -= 1
                if isinstance(key, str) and len(key.encode()) > size:
                    return "string_limit"
                if error := visit(child, depth + 1):
                    return error
        elif type(node) is str and len(node.encode()) > size:
            return "string_limit"
        return None

    return visit(value, 0)


class ValidationTests(unittest.TestCase):
    def test_source(self):
        source = VALIDATE.read_text("utf-8")
        self.assertTrue(source.startswith(DIALECT))
        self.assertIn(
            "pub fn validate(value: Value, limits: Limits) -> Result<Value, ValidationError>",
            source,
        )
        for code in ("invalid_number", "depth_limit", "item_limit", "string_limit"):
            self.assertIn(f'"{code}"', source)
        for forbidden in ("unsafe", ".unwrap(", ".expect(", "panic!("):
            self.assertNotIn(forbidden, source)

    def test_fixtures(self):
        for case in validation_cases():
            with self.subTest(case=case):
                if "parse_error" in case:
                    with self.assertRaises(ValueError):
                        value_oracle(case["input"])
                elif "number" in case:
                    token = case["number"]
                    try:
                        number = json.loads(
                            token,
                            parse_float=NumberToken,
                            parse_int=NumberToken,
                            parse_constant=NumberToken,
                        )
                    except ValueError:
                        number = None
                    self.assertFalse(
                        isinstance(number, NumberToken) and number == token
                    )
                    self.assertEqual(case["error"], "invalid_number")
                else:
                    value = json.loads(
                        case["input"], parse_float=NumberToken, parse_int=NumberToken
                    )
                    self.assertEqual(validation_error(value, case), case.get("error"))

    @unittest.skipUnless(shutil.which("rustc"), "optional Rust dialect cross-check")
    def test_validate(self):
        modules = [
            f"mod {path.stem} {{ {path.read_text('utf-8').removeprefix(DIALECT)} }}"
            for path in (SCALAR, VALUE, VALIDATE)
        ]
        checks = [
            """
            use scalar::{Cursor, Scalar};
            use value::{parse_value, ParseError, Value};
            use validate::{validate, Limits};
            fn main() {
        """
        ]
        for index, case in enumerate(validation_cases()):
            if "number" in case:
                data = list(case["number"].encode())
                expr = f"Value::Array(vec![Value::Scalar(Scalar::Number(String::from_utf8(vec!{data}).unwrap()))])"
            else:
                data = list(case["input"].encode())
                checks.append(f"let mut cursor = Cursor::new(&{data});")
                if "parse_error" in case:
                    self.assertEqual(case["parse_error"], "ExpectedKey")
                    checks.append(
                        "assert_eq!(parse_value(&mut cursor, 0), Err(ParseError::ExpectedKey));"
                    )
                    continue
                expr = "parse_value(&mut cursor, 0).unwrap()"
            fields = "".join(
                f"{key}: {case[key]},"
                for key in ("max_depth", "max_items", "max_string_bytes")
                if key in case
            )
            checks.append(f"""
                let limits = Limits {{ {fields} ..Limits::default() }};
                let result = validate({expr}, limits).map_err(|error| error.code());
            """)
            if "error" in case:
                expected = f'Err("{case["error"]}")'
            else:
                expected = f"Ok({value_oracle(case['input'])})"
            checks.append(f'assert_eq!(result, {expected}, "case {index}");')
        checks.append("""
            let check = |v| validate(v, Limits::default()).map_err(|e| e.code());
            let nested = |n| (0..n).fold(Value::Scalar(Scalar::Null),
                |v, _| Value::Array(vec![v]));
            let wide = |n| Value::Array((0..n).map(|_| Value::Scalar(Scalar::Null)).collect());
            let text = |n| Value::Scalar(Scalar::String("x".repeat(n)));
            assert_eq!(check(nested(64)), Ok(nested(64)));
            assert_eq!(check(nested(65)), Err("depth_limit"));
            assert_eq!(check(wide(1024)), Ok(wide(1024)));
            assert_eq!(check(wide(1025)), Err("item_limit"));
            assert_eq!(check(text(4096)), Ok(text(4096)));
            assert_eq!(check(text(4097)), Err("string_limit"));
        }
        """)
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "validation"
            subprocess.run(
                ["rustc", "--edition=2021", "-", "-o", binary],
                input="\n".join(modules + checks),
                text=True,
                check=True,
                timeout=60,
            )
            subprocess.run([binary], check=True, timeout=10)


REPLY = BRIDGE / "src/reply.rt"
STATUSES = {
    "ok": "Ok",
    "invalid_request": "InvalidRequest",
    "too_large": "TooLarge",
    "handler_error": "HandlerError",
}


def reply_cases():
    return json.loads((BRIDGE / "tests/reply_cases.json").read_text("utf-8"))


class ReplyEncodingTests(unittest.TestCase):
    def test_source(self):
        source = REPLY.read_text("utf-8")
        self.assertTrue(source.startswith(DIALECT))
        self.assertIn(
            "pub fn encode_reply(version: u32, status: Status, value: Value) -> Result<Bytes, EncodeError>",
            source,
        )
        self.assertIn("MAX_REPLY_BYTES: usize = 32", source)
        self.assertIn("Err(EncodeError::TooLarge)", source)
        for variant in STATUSES.values():
            self.assertIn(f"Status::{variant}", source)

    def test_fixtures(self):
        sizes = set()
        cases = reply_cases()
        self.assertEqual({case["status"] for case in cases}, set(STATUSES))
        for case in cases:
            with self.subTest(case=case):
                status = case["status"]
                payload = ["ok", case["value"]] if status == "ok" else ["error", status]
                line = (
                    json.dumps(
                        [case["version"], *payload], ensure_ascii=False, sort_keys=True
                    ).encode()
                    + b"\n"
                )
                limit = case.get("limit", 32)
                sizes.add((limit, len(line)))
                if len(line) > limit:
                    self.assertEqual(case["error"], "TooLarge")
                    self.assertNotIn("stdout", case)
                else:
                    self.assertEqual(case["stdout"].encode(), line)
                    self.assertNotIn("error", case)
        self.assertTrue({(32, 32), (32, 33), (20, 20), (19, 20)} <= sizes)

    @unittest.skipUnless(shutil.which("rustc"), "optional Rust dialect cross-check")
    def test_encode_reply(self):
        modules = [
            f"mod {path.stem} {{ {path.read_text('utf-8').removeprefix(DIALECT)} }}"
            for path in (READER, SCALAR, VALUE, VALIDATE, REPLY)
        ]
        checks = [
            r"""
            use reply::{encode_reply, encode_reply_with_limit, EncodeError, Status};
            use scalar::Scalar;
            use value::Value;
            fn main() {
                let number = |s: &str| Value::Scalar(Scalar::Number(s.to_owned()));
                assert_eq!(encode_reply(1, Status::Ok, number("-0.50E+2")),
                    Ok(b"[1, \"ok\", -0.50E+2]\n".to_vec()));
                for token in ["NaN", "1e999", "1, 2"] {
                    assert_eq!(encode_reply(1, Status::Ok, number(token)),
                        Err(EncodeError::InvalidValue(validate::ValidationError::InvalidNumber)));
                }
            """
        ]
        for index, case in enumerate(reply_cases()):
            value = value_oracle(json.dumps(case["value"]))
            args = f"{case['version']}, Status::{STATUSES[case['status']]}, {value}"
            if "limit" in case:
                call = f"encode_reply_with_limit({args}, {case['limit']})"
            else:
                call = f"encode_reply({args})"
            expected = (
                "Err(EncodeError::TooLarge)"
                if "error" in case
                else f"Ok(vec!{list(case['stdout'].encode())})"
            )
            checks.append(f'assert_eq!({call}, {expected}, "case {index}");')
        checks.append("}")
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "reply"
            subprocess.run(
                ["rustc", "--edition=2021", "-Adead_code", "-", "-o", binary],
                input="\n".join(modules + checks),
                text=True,
                check=True,
                timeout=60,
            )
            subprocess.run([binary], check=True, timeout=10)


if __name__ == "__main__":
    if sys.argv[1:3] == ["--case", "bounded_reader"]:
        sys.argv[1:3] = ["BoundedReaderTests"]
    elif sys.argv[1:3] == ["--case", "scalar_values"]:
        sys.argv[1:3] = ["ScalarTests"]
    elif sys.argv[1:3] == ["--case", "compound_values"]:
        sys.argv[1:3] = ["CompoundTests"]
    elif sys.argv[1:3] == ["--case", "validation"]:
        sys.argv[1:3] = ["ValidationTests"]
    elif sys.argv[1:3] == ["--case", "reply_encoding"]:
        sys.argv[1:3] = ["ReplyEncodingTests"]
    unittest.main()

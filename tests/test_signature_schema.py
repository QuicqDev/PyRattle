import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pyrattl.signatures import (
    ManifestError,
    SignatureSchemaError,
    load_manifest,
    validate_signature_schema,
)


def valid() -> dict[str, object]:
    return {
        "name": "count",
        "argument": {"name": "text", "type": "str", "codec": "json"},
        "result": {"type": "int", "codec": "json"},
        "protocol": "json",
        "errors": [{"name": "invalid_request", "message": "bad request"}],
    }


class SignatureSchemaTests(unittest.TestCase):
    def test_valid_scalar_signature(self) -> None:
        self.assertEqual(validate_signature_schema(valid())["name"], "count")

    def test_unsupported_type_has_source_location(self) -> None:
        schema = valid()
        schema["argument"] = {"name": "text", "type": "bytes", "codec": "json"}
        with self.assertRaisesRegex(SignatureSchemaError, r"signature\.argument\.type"):
            validate_signature_schema(schema)

    def test_duplicate_names(self) -> None:
        schema = valid()
        schema["result"] = {"name": "text", "type": "int", "codec": "json"}
        with self.assertRaisesRegex(SignatureSchemaError, "duplicate name"):
            validate_signature_schema(schema)

    def test_unknown_codec_fields(self) -> None:
        schema = valid()
        schema["argument"] = {
            "name": "text",
            "type": "str",
            "codec": {"name": "json", "width": 1},
        }
        with self.assertRaisesRegex(SignatureSchemaError, "unknown codec field"):
            validate_signature_schema(schema)

    def test_json_value_and_named_codec(self) -> None:
        schema = valid()
        schema["result"] = {"type": "json", "codec": {"name": "custom.reply"}}
        self.assertEqual(validate_signature_schema(json.dumps(schema)), schema)

    def test_required_fields(self) -> None:
        for key in valid():
            schema = valid()
            del schema[key]
            with (
                self.subTest(key=key),
                self.assertRaises(SignatureSchemaError) as caught,
            ):
                validate_signature_schema(schema)
            self.assertEqual(caught.exception.location.path, f"signature.{key}")

    def test_one_argument_object(self) -> None:
        for args in ([], [valid()["argument"]] * 2):
            with (
                self.subTest(args=args),
                self.assertRaisesRegex(SignatureSchemaError, "signature.argument"),
            ):
                validate_signature_schema(dict(valid(), argument=args))

    def test_explicit_codec_required(self) -> None:
        for result in (
            {"type": "int"},
            {"type": "int", "codec": " "},
            {"type": "int", "codec": {}},
        ):
            with (
                self.subTest(result=result),
                self.assertRaisesRegex(SignatureSchemaError, "signature.result.codec"),
            ):
                validate_signature_schema(dict(valid(), result=result))

    def test_multiline_locations(self) -> None:
        for schema, path, token in (
            (
                dict(valid(), result={"type": "bytes", "codec": "json"}),
                "result.type",
                '"bytes"',
            ),
            (
                dict(valid(), errors=[{"name": "bad"}, {"name": "bad"}]),
                "errors[1].name",
                '"bad"',
            ),
            (
                dict(
                    valid(),
                    result={"type": "int", "codec": {"name": "json", "width": 42}},
                ),
                "result.codec.width",
                "42",
            ),
        ):
            source = json.dumps(schema, indent=2)
            with (
                self.subTest(path=path),
                self.assertRaises(SignatureSchemaError) as caught,
            ):
                validate_signature_schema(source)
            location = caught.exception.location
            self.assertEqual(location.path, f"signature.{path}")
            prefix = source[: source.rindex(token)]
            self.assertEqual(location.line, prefix.count("\n") + 1)
            self.assertEqual(location.column, len(prefix.split("\n")[-1]) + 1)

    def test_literal_member_names_have_exact_locations(self) -> None:
        for name in ("a.b", "a[0]", "[", "", '"', " "):
            schema = dict(valid(), errors=[{"name": "invalid", name: 123}])
            source = json.dumps(schema)
            with (
                self.subTest(name=name),
                self.assertRaises(SignatureSchemaError) as caught,
            ):
                validate_signature_schema(source)
            self.assertEqual(caught.exception.location.column, source.index("123") + 1)

    def test_manifest_escapes_untrusted_fields(self) -> None:
        key = "\x1b[2Jx\nManifest valid."
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "signatures.json"
            for data in ({key: True}, {"version": 1, "signatures": [{key: True}]}):
                path.write_text(json.dumps(data))
                with self.assertRaises(ManifestError) as caught:
                    load_manifest(path)
                message = str(caught.exception)
                self.assertNotIn("\x1b", message)
                self.assertNotIn("\n", message)
                self.assertIn(repr(key), message)

    def test_manifest_byte_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "signatures.json"
            data = (
                json.dumps({"version": 1, "signatures": [valid()]})
                .encode()
                .ljust(1 << 20)
            )
            path.write_bytes(data)
            self.assertEqual(load_manifest(path).version, 1)
            path.write_bytes(data + b" ")
            with self.assertRaisesRegex(ManifestError, "1 MiB"):
                load_manifest(path)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires FIFOs")
    def test_manifest_rejects_fifo_without_writer(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fifo"
            os.mkfifo(path)
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import sys; from pathlib import Path; from pyrattl.signatures import load_manifest; load_manifest(Path(sys.argv[1]))",
                    str(path),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertRegex(result.stderr, "ManifestError: .*regular file")

    def test_load_versioned_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "signatures.json"
            path.write_text(json.dumps({"version": 1, "signatures": [valid()]}))
            manifest = load_manifest(path)
        self.assertEqual(manifest.version, 1)
        self.assertEqual(manifest.signatures[0]["name"], "count")

    def test_manifest_rejects_unknown_fields_with_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "signatures.json"
            path.write_text(
                json.dumps({"version": 1, "signatures": [dict(valid(), extra=True)]})
            )
            with self.assertRaisesRegex(ManifestError, r"signatures\[0\]\.extra"):
                load_manifest(path)

    def test_manifest_allow_unknown_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "signatures.json"
            path.write_text(
                json.dumps({"version": 1, "future": True, "signatures": [valid()]})
            )
            self.assertEqual(
                len(load_manifest(path, strict_unknown_fields=False).signatures), 1
            )

    def test_manifest_never_executes_json_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "signatures.json"
            marker = Path(directory) / "executed"
            codec = f"__import__('pathlib').Path({str(marker)!r}).touch()"
            signature = dict(valid(), result={"type": "int", "codec": codec})
            path.write_text(json.dumps({"version": 1, "signatures": [signature]}))
            self.assertEqual(load_manifest(path).signatures, (signature,))
            self.assertFalse(marker.exists())

    def test_manifest_rejects_ambiguous_input(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "signatures.json"
            for data, reason in (
                (bytes([255]), "UTF-8"),
                (b'{"version":1,"version":1}', "duplicate object member"),
                (b'{"future":NaN}', "invalid JSON constant"),
                (
                    json.dumps(
                        {"version": 1, "signatures": [valid(), json.dumps(valid())]}
                    ).encode(),
                    "manifest.signatures[1]: expected an object",
                ),
                (
                    json.dumps(
                        {"version": 1, "signatures": [valid(), valid()]}
                    ).encode(),
                    "manifest.signatures[1].name: duplicate signature name",
                ),
            ):
                with self.subTest(reason=reason):
                    path.write_bytes(data)
                    with self.assertRaises(ManifestError) as caught:
                        load_manifest(path, strict=False)
                    self.assertEqual(caught.exception.path, path)
                    self.assertIn(reason, str(caught.exception))

    def test_duplicate_json_members(self) -> None:
        source = '{"name":"first",' + json.dumps(valid())[1:]
        with self.assertRaisesRegex(SignatureSchemaError, "duplicate object member"):
            validate_signature_schema(source)

import json
import subprocess
import sys
import unittest
from pathlib import Path
from typing import cast
from unittest.mock import patch

from pyrattl import Program
from pyrattl.adapter import Adapter, byte_count_v1

PROTOCOL = Path(__file__).resolve().parents[1] / "protocol"
REFERENCE = Program(sys.executable, "-I", str(PROTOCOL / "reference.py"), timeout=5)


def fake(script: str) -> Program:
    return Program(sys.executable, "-I", "-c", script, timeout=5)


class AdapterTests(unittest.TestCase):
    def test_custom_protocol(self) -> None:
        def decode(value: int, reply: object) -> bool:
            if type(reply) is not bool:
                raise ValueError("expected a boolean")
            return reply

        positive: Adapter[int, bool] = Adapter(
            fake("import json, sys; print(json.dumps(json.load(sys.stdin)['n'] > 0))"),
            int,
            bool,
            encode=lambda n: {"n": n},
            decode=decode,
        )
        self.assertIs(positive(2), True)
        self.assertIs(positive(-1), False)
        with self.assertRaisesRegex(TypeError, "argument.*int"):
            positive(True)

    def test_unsupported_annotations(self) -> None:
        for annotation in (float, list[str], str | int, "str", object):
            with self.subTest(annotation=annotation):
                invalid = cast(type[str], annotation)
                with self.assertRaisesRegex(TypeError, "unsupported argument"):
                    Adapter(REFERENCE, invalid, int, encode=str, decode=lambda x, y: 0)
                with self.assertRaisesRegex(TypeError, "unsupported return"):
                    Adapter(REFERENCE, int, invalid, encode=str, decode=lambda x, y: "")

    def test_decoder_cannot_return_bool_as_int(self) -> None:
        call: Adapter[str, int] = Adapter(
            fake("print(1)"), str, int, encode=str, decode=lambda x, y: True
        )
        with self.assertRaisesRegex(TypeError, "return value.*int"):
            call("x")


class ByteCountTests(unittest.TestCase):
    def test_shared_vectors(self) -> None:
        count = byte_count_v1(REFERENCE)
        cases = json.loads((PROTOCOL / "fixtures.json").read_text(encoding="utf-8"))
        errors = {"too_large": b'[1, "error", "too_large"]\n'}
        for case in cases:
            with self.subTest(name=case["name"]):
                version, status, value = json.loads(case["stdout"])
                self.assertEqual(version, 1)
                if status == "ok":
                    _, text = json.loads(case["stdin"])
                    result: int = count(text)
                    self.assertEqual(result, value)
                else:
                    self.assertEqual(status, "error")
                    errors[value] = case["stdout"].encode("ascii")

        # Invalid wire frames cannot be sent through the typed call.
        for code, frame in errors.items():
            with (
                self.subTest(code=code),
                patch.object(
                    REFERENCE,
                    "run_bytes",
                    return_value=subprocess.CompletedProcess([], 0, frame, b""),
                ),
                self.assertRaisesRegex(ValueError, code),
            ):
                count("x")

    def test_invalid_arguments_do_not_launch(self) -> None:
        count = byte_count_v1(REFERENCE)
        with patch.object(REFERENCE, "run_bytes") as run:
            for value in (None, 1, True, b"text", ["x"]):
                with (
                    self.subTest(value=value),
                    self.assertRaisesRegex(TypeError, "argument.*str"),
                ):
                    count(cast(str, value))
            for text in ("\ud800", "\udfff", "雪" * 1400, "\0" * 700):
                with self.assertRaises(ValueError):
                    count(text)
            run.assert_not_called()

    def test_serialized_limit(self) -> None:
        count = byte_count_v1(REFERENCE)
        text = "x" * (4096 - len('[1, ""]') - 1)
        self.assertEqual(count(text), len(text))
        with self.assertRaisesRegex(ValueError, "4096"):
            count(text + "x")

    def test_bad_envelopes_and_counts(self) -> None:
        count = byte_count_v1(REFERENCE)
        for reply in (
            None,
            {},
            [],
            [1, "ok"],
            [1, "ok", 1, None],
            [True, "ok", 1],
            [1.0, "ok", 1],
            [2, "ok", 1],
            [1, "OK", 1],
            [1, "error", "other"],
            [1, "error", []],
            *([1, "ok", value] for value in (True, 1.0, "1", None, -1, 2, 4090)),
        ):
            with (
                self.subTest(reply=reply),
                patch.object(
                    REFERENCE,
                    "run_bytes",
                    return_value=subprocess.CompletedProcess(
                        [], 0, json.dumps(reply).encode() + b"\n", b""
                    ),
                ),
                self.assertRaises(ValueError),
            ):
                count("x")

    def test_exact_response_bytes(self) -> None:
        line = b'[1, "ok", 1]'
        for frame in (
            line,
            line + b"\n\n",
            line + b"\r\n",
            line + b" \n",
            b'[1,"ok",1]\n',
            b'[1, "\\u006fk", 1]\n',
            b"\xff\n",
        ):
            program = fake(f"import sys; sys.stdout.buffer.write({frame!r})")
            with (
                self.subTest(frame=frame),
                self.assertRaisesRegex(ValueError, "exact v1"),
            ):
                byte_count_v1(program)("x")

    def test_nonempty_stderr(self) -> None:
        program = fake(
            r"""import sys; sys.stdout.buffer.write(b'[1, "ok", 1]\n'); sys.stderr.write('warning')"""
        )
        with self.assertRaisesRegex(ValueError, "stderr"):
            byte_count_v1(program)("x")

    def test_transport_failures_propagate(self) -> None:
        with self.assertRaisesRegex(ValueError, "exact v1"):
            byte_count_v1(fake("print('not json')"))("x")
        with self.assertRaises(subprocess.CalledProcessError):
            byte_count_v1(fake("""print('[1, "ok", 1]'); raise SystemExit(7)"""))("x")


if __name__ == "__main__":
    unittest.main()

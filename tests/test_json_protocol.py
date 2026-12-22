import json
import math
import os
import subprocess
import sys
import unittest

from pyrattl import run_json


class JsonProtocolTests(unittest.TestCase):
    def test_none_sends_null_line_then_eof(self):
        script = "import sys; print(list(sys.stdin.buffer.read()))"
        received = run_json(sys.executable, None, "-c", script, timeout=5)
        self.assertEqual(bytes(received), b"null" + os.linesep.encode("ascii"))

    def test_scalar_with_surrounding_whitespace(self):
        result = run_json(sys.executable, {}, "-c", r"print(' \tfalse\n ', end='')")
        self.assertIs(result, False)

    def test_nonfinite_response_cannot_be_sent_back(self):
        result = run_json(
            sys.executable,
            {},
            "-c",
            """print('[NaN, Infinity, -Infinity, 1e400, "NaN"]')""",
        )
        self.assertTrue(math.isnan(result[0]))
        self.assertEqual(result[1:], [math.inf, -math.inf, math.inf, "NaN"])
        with self.assertRaises(ValueError):
            run_json(sys.executable, result, "-c", "print('null')")

    def test_malformed_stdout_preserved_in_decode_error(self):
        for output in (" \t", '{"x":', "\ufeff{}", "debug\n{}", "{}\ndebug"):
            with self.subTest(output=output):
                with self.assertRaises(json.JSONDecodeError) as caught:
                    run_json(
                        sys.executable,
                        {},
                        "-X",
                        "utf8",
                        "-c",
                        f"print({output!r}, end='')",
                    )
                self.assertEqual(caught.exception.doc, output)

    def test_invalid_utf8_on_stderr_prevents_valid_response(self):
        script = r"import sys; print('true'); sys.stderr.buffer.write(b'\xff')"
        with self.assertRaises(UnicodeDecodeError):
            run_json(sys.executable, {}, "-c", script)

    def test_valid_json_does_not_override_process_failure(self):
        script = "import sys; print('true'); sys.exit(3)"
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            run_json(sys.executable, {}, "-c", script)
        self.assertEqual(caught.exception.returncode, 3)
        self.assertEqual(caught.exception.stdout, "true\n")

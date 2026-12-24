"""Exercise the Python callers with stand-ins only. No Rattle builds or proofs."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAT = ROOT / "integration/run.py"
COUNT = ROOT / "examples/word_count/count.py"
JSON_ECHO = ROOT / "examples/json_echo/main.py"


def invoke(script: Path, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-I", script, *args],
        check=False,
        capture_output=True,
        timeout=20,
    )


class FixtureTests(unittest.TestCase):
    def test_cat_availability(self) -> None:
        optional = invoke(CAT)
        self.assertEqual(optional.returncode, 0, optional.stderr)
        self.assertIn(b"skipped=2", optional.stderr)
        self.assertEqual(invoke(CAT, "--required").returncode, 2)
        self.assertEqual(invoke(CAT, "--cat", "relative").returncode, 2)

    @unittest.skipUnless(os.name == "posix", "stand-ins use executable scripts")
    def test_cat_rejects_bad_echoes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "fake cat"
            for command, case in (
                ("sed 's/true/1/'", b"test_json"),
                ("cat; echo warning >&2", b"test_text"),
                ("cat; exit 1", b"test_json"),
            ):
                with self.subTest(command=command):
                    fixture.write_text("#!/bin/sh\n" + command + "\n")
                    fixture.chmod(0o700)
                    result = invoke(CAT, "--required", "--cat", fixture)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(b"FAILED", result.stderr)
                    self.assertIn(b": " + case, result.stderr)

    @unittest.skipUnless(os.name == "posix", "stand-ins use executable scripts")
    def test_word_count_caller(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "fake word count"
            fixture.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "text, = sys.argv[1:]\n"
                "print(len(text.split()))\n"
            )
            fixture.chmod(0o700)
            for text, expected in (("snow  雪 falls", b"3\n"), ("", b"0\n")):
                with self.subTest(text=text):
                    result = invoke(COUNT, fixture, text)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, expected)
                    self.assertEqual(result.stderr, b"")

            fixture.write_text("#!/bin/sh\nprintf '3\\r\\n'\n")
            self.assertEqual(invoke(COUNT, fixture, "a b c").stdout, b"3\r\n")
            for command in ("echo warning >&2", "exit 1"):
                fixture.write_text(f"#!/bin/sh\necho 3\n{command}\n")
                result = invoke(COUNT, fixture, "a b c")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")

    @unittest.skipUnless(os.name == "posix", "stand-ins use executable scripts")
    def test_json_echo_caller(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "fake json echo"
            fixture.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "print(json.dumps(json.load(sys.stdin), ensure_ascii=False))\n"
            )
            fixture.chmod(0o700)
            result = invoke(JSON_ECHO, fixture)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                result.stdout,
                b'{"message": "Hello from PyRattle", "values": [1, 2, 3]}\n',
            )
            self.assertEqual(result.stderr, b"")

            fixture.write_text("#!/bin/sh\necho warning >&2\n")
            result = invoke(JSON_ECHO, fixture)
            self.assertNotEqual(result.returncode, 0)

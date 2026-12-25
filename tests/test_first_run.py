"""Replay the installed tutorial outside the source checkout."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

GUIDE = Path(__file__).resolve().parents[1] / "docs" / "first-run.md"


class FirstRunTests(unittest.TestCase):
    def setUp(self):
        guide = GUIDE.read_text(encoding="utf-8")
        self.reference, self.echo = [
            block.split("\n```", 1)[0] for block in guide.split("```python\n")[1:]
        ]

    def replay(self, code):
        with TemporaryDirectory() as directory:
            (Path(directory) / "first_run.py").write_text(code, encoding="utf-8")
            return subprocess.run(
                [sys.executable, "-I", "-X", "utf8", "first_run.py"],
                cwd=directory,
                check=False,
                capture_output=True,
                encoding="utf-8",
                timeout=30,
            )

    def test_reference(self):
        result = self.replay(self.reference)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Hello, 雪!\nMontréal ['json-argv']\n")
        self.assertIn('text.run(input="")', self.reference)
        self.assertIn('binary.run_bytes(input=b"")', self.reference)

    def test_rejects_boolean_in_place_of_zero(self):
        code = self.reference.replace(
            "request = json.load(sys.stdin);",
            "request = json.load(sys.stdin); request['values'][1] = False;",
        )
        self.assertNotEqual(code, self.reference)
        result = self.replay(code)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("AssertionError", result.stderr)

    @unittest.skipUnless(os.access("/bin/cat", os.X_OK), "requires /bin/cat")
    def test_plain_echo(self):
        result = self.replay(self.echo)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Echo passed\n")

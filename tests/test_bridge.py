import json
import subprocess
import sys
import unittest
from pathlib import Path

from pyrattl import run, run_json


class BridgeTests(unittest.TestCase):
    def test_text_and_literal_arguments(self):
        arg = "a b; $HOME & echo"
        result = run(
            Path(sys.executable),
            "-c",
            "import sys; print(sys.argv[1]); print(input())",
            arg,
            input="hello",
        )
        self.assertEqual(result.stdout, arg + "\nhello\n")

    def test_json(self):
        data = {"items": ["雪", None, True, 7]}
        self.assertEqual(
            run_json(sys.executable, data, "-X", "utf8", "-c", "print(input())"), data
        )

    def test_invalid_response(self):
        with self.assertRaises(json.JSONDecodeError):
            run_json(sys.executable, {}, "-c", "print('oops')")

    def test_failure(self):
        args = (sys.executable, "-c", "import sys; sys.exit('failed')")
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            run(*args)
        self.assertIn("failed", caught.exception.stderr)
        self.assertEqual(run(*args, check=False).returncode, 1)

    def test_timeout(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            run(sys.executable, "-c", "import time; time.sleep(10)", timeout=0.1)

    def test_missing(self):
        with self.assertRaises(FileNotFoundError):
            run("./missing-rattle-binary")

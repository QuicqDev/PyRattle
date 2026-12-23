"""Keep the original PyPI 0.0.1 examples runnable against installed wheels."""

import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path

from pyrattl import run, run_json


class PublishedExamples(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "relative executable fixtures use sh")
    def test_caller_supplied_programs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, script in (
                ("hello_rattle", "import sys; print('Hello, ' + sys.argv[1])"),
                (
                    "sort_numbers",
                    "import json, sys; print(json.dumps(sorted(json.load(sys.stdin)['values'])))",
                ),
            ):
                program = root / name
                command = shlex.join([sys.executable, "-I", "-c", script])
                program.write_text(
                    f'#!/bin/sh\nexec {command} "$@"\n', encoding="utf-8"
                )
                program.chmod(0o700)

            previous = Path.cwd()
            try:
                os.chdir(root)
                result = run("./hello_rattle", "Alice", timeout=5)
                self.assertEqual(result.stdout, "Hello, Alice\n")
                answer = run_json("./sort_numbers", {"values": [3, 1, 2]}, timeout=5)
                self.assertEqual(answer, [1, 2, 3])
            finally:
                os.chdir(previous)

    @unittest.skipUnless(os.access("/bin/cat", os.X_OK), "requires /bin/cat")
    def test_linux_echo(self) -> None:
        self.assertEqual(run_json("/bin/cat", {"value": 42}), {"value": 42})

    @unittest.skipUnless(os.access("/bin/cat", os.X_OK), "requires /bin/cat")
    def test_published_keyword_calls(self) -> None:
        result = run(executable="/bin/cat", input="hello\n", timeout=5, check=False)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "hello\n")
        payload = {"value": "雪"}
        self.assertEqual(
            run_json(executable="/bin/cat", payload=payload, timeout=5), payload
        )

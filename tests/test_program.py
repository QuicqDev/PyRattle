import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl import Program


class ProgramTests(unittest.TestCase):
    def test_fresh_processes_and_arguments(self):
        program = Program(
            Path(sys.executable),
            "-c",
            "import os, sys; print(os.getpid()); print(sys.argv[1:]); print(input())",
            "fixed",
        )
        first = program.run("a b", input="one").stdout.splitlines()
        second = program.run("$HOME", input="two").stdout.splitlines()
        self.assertNotEqual(first[0], second[0])
        self.assertEqual(first[1:], ["['fixed', 'a b']", "one"])
        self.assertEqual(second[1:], ["['fixed', '$HOME']", "two"])

    def test_json(self):
        program = Program(
            sys.executable,
            "-X",
            "utf8",
            "-c",
            "import sys; print(input() if sys.argv[1] == 'echo' else 'null')",
        )
        for payload in ({"items": ["雪", None]}, [1, 2]):
            self.assertEqual(program.run_json(payload, "echo"), payload)

    def test_relative_path_is_fixed_at_construction(self):
        original = Path.cwd()
        with TemporaryDirectory() as directory:
            try:
                os.chdir(Path(sys.executable).parent)
                program = Program(Path(sys.executable).name)
                os.chdir(directory)
                result = program.run("-c", "import os; print(os.getcwd())")
                self.assertEqual(result.stdout.strip(), str(Path.cwd()))
            finally:
                os.chdir(original)

    def test_timeout_override_is_per_call(self):
        program = Program(
            sys.executable,
            "-c",
            "import time; time.sleep(0.2); print(42)",
            timeout=0.01,
        )
        self.assertEqual(program.run_json(None, timeout=5), 42)
        with self.assertRaises(subprocess.TimeoutExpired):
            program.run()
        with self.assertRaises(subprocess.TimeoutExpired):
            program.run_json(None)

    def test_exit_status(self):
        program = Program(sys.executable, "-c", "raise SystemExit(3)")
        self.assertEqual(program.run(check=False).returncode, 3)
        with self.assertRaises(subprocess.CalledProcessError):
            program.run()
        with self.assertRaises(subprocess.CalledProcessError):
            program.run_json({})

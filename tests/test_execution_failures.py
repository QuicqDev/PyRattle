import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl import run


class ExecutionTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "requires POSIX pipe metadata")
    def test_empty_input_uses_a_pipe_and_reaches_eof(self) -> None:
        # Both streams yield EOF, but only explicit input should create a pipe.
        script = """
import os, stat, sys
print(stat.S_ISFIFO(os.fstat(0).st_mode))
print(repr(sys.stdin.read()))
"""
        for value, is_pipe in ((None, False), ("", True)):
            with self.subTest(input=value):
                result = run(sys.executable, "-c", script, input=value, timeout=5)
                self.assertEqual(result.stdout, f"{is_pipe}\n''\n")

    @unittest.skipUnless(os.name == "posix", "requires executable symlinks")
    def test_executable_path_with_spaces(self) -> None:
        with TemporaryDirectory() as directory:
            executable = Path(directory) / "python with spaces"
            executable.symlink_to(sys.executable)
            result = run(executable, "-c", "print('ok')", timeout=5)
            self.assertEqual(result.stdout, "ok\n")

    def test_literal_arguments_preserve_boundaries(self) -> None:
        args = ["", "two words", "'quoted'", '"double"', "$(echo expanded)", "*", ""]
        script = "import json, sys; print(json.dumps(sys.argv[1:]))"
        result = run(sys.executable, "-c", script, *args, timeout=5)
        self.assertEqual(json.loads(result.stdout), args)

    @unittest.skipUnless(os.name == "posix", "requires POSIX execute permissions")
    def test_permission_denied_even_with_check_disabled(self) -> None:
        with TemporaryDirectory() as directory:
            executable = Path(directory) / "nonexecutable"
            executable.touch(mode=0o600)
            for check in (True, False):
                with self.subTest(check=check), self.assertRaises(PermissionError):
                    run(executable, check=check, timeout=5)

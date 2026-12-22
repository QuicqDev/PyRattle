import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pyrattl import Program, run, run_bytes, run_json


class ExecutionTests(unittest.TestCase):
    def test_binary_streams(self):
        data = bytes(range(256)) + b"\r\n\x00\xff"
        script = (
            "import sys; data = sys.stdin.buffer.read(); "
            "sys.stdout.buffer.write(data); sys.stderr.buffer.write(data[::-1])"
        )
        result = run_bytes(Path(sys.executable), "-c", script, input=data)
        self.assertIsInstance(result, subprocess.CompletedProcess)
        self.assertEqual(result.stdout, data)
        self.assertEqual(result.stderr, data[::-1])
        self.assertEqual(run_bytes(sys.executable, "-c", script).stdout, b"")

    def test_binary_failure_and_arguments(self):
        program = Program(
            sys.executable,
            "-c",
            "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); "
            "sys.stderr.buffer.write(bytes([255])); sys.exit(3)",
            "fixed",
        )
        result = program.run_bytes("a b", input=b"\x80", check=False)
        self.assertEqual(result.args[-2:], ["fixed", "a b"])
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout, b"\x80")
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            program.run_bytes(input=b"\x80")
        self.assertEqual(caught.exception.stdout, b"\x80")
        self.assertEqual(caught.exception.stderr, b"\xff")

    def test_binary_timeout(self):
        program = Program(
            sys.executable, "-c", "import time; time.sleep(0.2)", timeout=0.01
        )
        self.assertEqual(program.run_bytes(timeout=5).returncode, 0)
        with self.assertRaises(subprocess.TimeoutExpired):
            program.run_bytes()

    def test_child_directory_and_replacement_environment(self):
        original = Path.cwd()
        script = (
            "import json, os; "
            "print(json.dumps([os.getcwd(), os.getenv('PYRATTL_CHILD'), "
            "os.getenv('PYRATTL_PARENT')]))"
        )
        args = ("-c", script)
        program = Program(sys.executable, *args)
        env = {"PYRATTL_CHILD": "child"}
        with (
            TemporaryDirectory() as directory,
            patch.dict(os.environ, PYRATTL_PARENT="parent"),
        ):
            cwd = Path(directory)
            expected = [str(cwd.resolve()), "child", None]
            self.assertEqual(
                json.loads(run(sys.executable, *args, cwd=cwd, env=env).stdout),
                expected,
            )
            self.assertEqual(
                json.loads(run_bytes(sys.executable, *args, cwd=cwd, env=env).stdout),
                expected,
            )
            self.assertEqual(
                run_json(sys.executable, {}, *args, cwd=cwd, env=env), expected
            )
            self.assertEqual(json.loads(program.run(cwd=cwd, env=env).stdout), expected)
            self.assertEqual(
                json.loads(program.run_bytes(cwd=cwd, env=env).stdout), expected
            )
            self.assertEqual(program.run_json({}, cwd=cwd, env=env), expected)
            self.assertEqual(Path.cwd(), original)
            self.assertEqual(os.environ["PYRATTL_PARENT"], "parent")
            self.assertEqual(program.run_json({}, env={}), [str(original), None, None])
            self.assertEqual(
                program.run_json({}),
                [str(original), os.getenv("PYRATTL_CHILD"), "parent"],
            )

    def test_relative_executable_resolves_before_child_directory(self):
        executable = Path(sys.executable)
        original = Path.cwd()
        with TemporaryDirectory() as directory:
            try:
                os.chdir(executable.parent)
                result = run_bytes(executable.name, "-c", "print(42)", cwd=directory)
                self.assertEqual(result.stdout.strip(), b"42")
            finally:
                os.chdir(original)

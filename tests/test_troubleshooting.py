"""Exercise the guide's public diagnostics against real local failures."""

import errno
import io
import runpy
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl import Program

GUIDE = Path(__file__).resolve().parents[1] / "docs" / "troubleshooting.md"


class TroubleshootingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        code = (
            GUIDE.read_text(encoding="utf-8")
            .split("```python\n", 1)[1]
            .split("```", 1)[0]
        )
        cls.output = io.StringIO()
        with TemporaryDirectory() as directory, redirect_stdout(cls.output):
            script = Path(directory) / "diagnose.py"
            script.write_text(code, encoding="utf-8")
            cls.example = runpy.run_path(str(script))

    def test_nonzero_status_and_streams(self) -> None:
        self.assertEqual(self.output.getvalue(), "Child exited with status 7.\n")
        program: Program = self.example["program"]
        command = [sys.executable, *self.example["argv"], "private argument"]
        text = program.run("private argument", input="sample\n", check=False)
        self.assertEqual(text.args, command)
        self.assertEqual(text.returncode, 7)
        self.assertEqual(text.stdout, "sample\n")
        self.assertEqual(text.stderr, "private argument\n")

        raw = program.run_bytes("private argument", input=b"sample\n", check=False)
        self.assertEqual(raw.args, command)
        self.assertEqual(raw.returncode, 7)
        self.assertEqual(raw.stdout.splitlines(), [b"sample"])
        self.assertEqual(raw.stderr.splitlines(), [b"private argument"])

        with self.assertRaises(subprocess.CalledProcessError) as caught:
            program.run_json("private input", "private argument")
        error = caught.exception
        self.assertEqual(error.cmd, command)
        self.assertEqual(error.returncode, 7)
        self.assertEqual(error.stdout, '"private input"\n')
        self.assertEqual(error.stderr, "private argument\n")
        self.assertEqual(
            self.example["diagnosis"](error), "Child exited with status 7."
        )

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux executable errors")
    def test_launch_errors(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "private executable"
            path.write_bytes(b"invalid executable format\n")
            program = Program(path, "private argument", timeout=5)
            path.chmod(0o600)
            with self.assertRaises(PermissionError) as denied:
                program.run(input="private input", check=False)
            self.assertEqual(denied.exception.errno, errno.EACCES)
            self.assertEqual(
                self.example["diagnosis"](denied.exception),
                "Permission denied. Check execute permissions and mount policy.",
            )

            path.chmod(0o700)
            with self.assertRaises(OSError) as invalid:
                program.run_bytes(input=b"private input", check=False)
            self.assertEqual(invalid.exception.errno, errno.ENOEXEC)
            self.assertEqual(
                self.example["diagnosis"](invalid.exception),
                "Wrong format. Check the target OS, CPU and script interpreter.",
            )

    def test_timeout(self) -> None:
        child = (
            "import sys, time; print(input(), flush=True); "
            "print(sys.argv[1], file=sys.stderr, flush=True); time.sleep(30)"
        )
        program = Program(sys.executable, "-I", "-c", child, timeout=0.5)
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            program.run_json("private input", "private argument")
        self.assertEqual(
            self.example["diagnosis"](caught.exception),
            "Timeout. Check input framing and blocked I/O before retrying.",
        )

"""Test the opt-in zlib runner with Python stand-ins only."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[1] / "integration" / "zlib_run.py"


def run_harness(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", RUNNER, *args],
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )


class ZlibIntegrationTests(unittest.TestCase):
    def test_optional_skip(self) -> None:
        result = run_harness()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("skipped", result.stderr)

    def test_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            for flag, other in (
                ("--compress", "--decompress"),
                ("--decompress", "--compress"),
            ):
                with self.subTest(flag=flag):
                    result = run_harness(flag, "relative")
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(f"{flag} must be an absolute path", result.stderr)
                for path in (None, Path(directory) / "absent", Path(directory)):
                    with self.subTest(flag=flag, path=path):
                        args = [] if path is None else [flag, path]
                        result = run_harness("--required", other, sys.executable, *args)
                        self.assertEqual(result.returncode, 2, result.stderr)
                        self.assertIn(flag, result.stderr.split("error:")[-1])

    @unittest.skipUnless(os.name == "posix", "stand-ins use executable scripts")
    def test_stand_ins(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            compress = Path(directory) / "fake compress"
            decompress = Path(directory) / "fake decompress"
            header = "#!/usr/bin/env python3\nimport sys, zlib\ndata = sys.stdin.buffer.read()\n"
            compress.write_text(
                header + "sys.stdout.buffer.write(zlib.compress(data))\n"
            )
            decoder = header + (
                "try:\n"
                "    sys.stdout.buffer.write(zlib.decompress(data))\n"
                "except zlib.error:\n"
                "    sys.exit(2)\n"
            )
            decompress.write_text(decoder)
            args = ("--required", "--compress", compress, "--decompress", decompress)
            compress.chmod(0o700)
            self.assertEqual(run_harness(*args).returncode, 2)
            decompress.chmod(0o700)
            result = run_harness(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Ran 2 tests", result.stderr)
            self.assertNotIn("skipped", result.stderr)

            decompress.write_text(decoder.replace("exit(2)", "exit(1)"))
            result = run_harness(*args)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("FAIL: test_invalid_stream", result.stderr)

            for behavior, diagnostic in (
                ("sys.exit(2 if len(data) == 2 else 0)", "bad checksum"),
                ("print('warning', file=sys.stderr); sys.exit(2)", "warning"),
            ):
                with self.subTest(behavior=behavior):
                    decompress.write_text(decoder.replace("sys.exit(2)", behavior))
                    result = run_harness(*args)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(diagnostic, result.stderr)

            decompress.write_text(decoder)
            compress.write_text(
                header + "sys.stdout.buffer.write(zlib.compress(data[:262144]))\n"
            )
            result = run_harness(*args)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("multi-buffer", result.stderr)

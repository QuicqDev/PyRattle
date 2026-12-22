"""Exercise the isolated CLI without launching any benchmark workers."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = (HERE / "base1.md").read_text(encoding="ascii").splitlines()
ROW = "| 64 | text | 2.000 | 3.000 | 4.000 | 5.000 | 500.0 | 0.031 | 10000 | 100.0 |"


class ThresholdTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def check(self, *paths: Path | str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", HERE / "check.py", *paths],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
            cwd=self.root,
        )

    def report(self, name: str, row: str = ROW) -> Path:
        path = self.root / name
        path.write_text("\n".join([*BASE[:2], row, *BASE[3:]]), encoding="ascii")
        return path

    def test_recorded_runs(self) -> None:
        result = self.check(*sorted(HERE.glob("run?.md")))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout.count("RSS KiB"), 12)
        self.assertIn("12 alerts across 12 cases", result.stdout)

    def test_limits_and_outlier(self) -> None:
        reference = [self.report(f"ref{i}") for i in range(3)]
        edge = "| 64 | text | 2.500 | 3.000 | 4.000 | 5.000 | 400.0 | 0.024 | 11000 | 110.0 |"
        slow = "| 64 | text | 2.501 | 3.000 | 4.000 | 5.000 | 399.9 | 0.024 | 11001 | 110.1 |"
        paths = [self.report("a", edge), self.report("b", slow), self.report("c", edge)]
        result = self.check(*paths, "--reference", *reference)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.report("c", slow)
        result = self.check(*paths, "--reference", *reference)
        self.assertEqual(result.returncode, 1, result.stderr)
        for metric in ("p50 ms", "Calls/s", "RSS KiB", "Peak KiB"):
            self.assertIn(f"64 text {metric}", result.stdout)

    def test_invalid_input(self) -> None:
        a, b = self.report("a"), self.report("b")
        for path in (a, self.root, self.root / "missing"):
            self.assertEqual(self.check(a, b, path).returncode, 2)
        for row in ("", BASE[3], ROW + "\n" + ROW, "x" * 8193):
            self.assertEqual(self.check(a, b, self.report("c", row)).returncode, 2)
        for value in ("NaN", "inf", "1e999", "-1.000", "0.000", "3.100"):
            with self.subTest(value=value):
                bad = self.report("c", ROW.replace("2.000", value))
                self.assertEqual(self.check(a, b, bad).returncode, 2)

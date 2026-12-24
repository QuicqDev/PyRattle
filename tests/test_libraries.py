import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_libraries.py"
_NAMES = ("core", "os", "access", "heap", "global", "alloc", "std")
_SUFFIXES = (".rti", ".rtc", ".rts", ".rtg")


class LibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.original = root / "original"
        self.copy = root / "copy"
        self.record = root / "inventory.json"
        for name in _NAMES:
            (self.original / name).mkdir(parents=True)
            for suffix in _SUFFIXES:
                (self.original / name / (name + suffix)).write_bytes(
                    (name + suffix).encode()
                )
        shutil.copytree(self.original, self.copy)

    def run_checker(self, *args: str | Path, success: bool = True) -> str:
        result = subprocess.run(
            [sys.executable, "-I", _SCRIPT, *args],
            capture_output=True,
            check=False,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0 if success else 2, result.stderr)
        if not success:
            self.assertEqual(result.stdout, "")
            return result.stderr
        return result.stdout

    def test_copied_inventory(self) -> None:
        report = self.run_checker(self.original)
        self.record.write_text(report, encoding="utf-8")
        self.assertEqual(self.run_checker(self.copy, "--check", self.record), report)
        graph = json.loads(report)
        self.assertEqual(
            graph["binary"], {"name": "bank", "dependencies": ["core", "std"]}
        )
        self.assertEqual([entry["name"] for entry in graph["libraries"]], list(_NAMES))
        for entry in graph["libraries"]:
            name = entry["name"]
            self.assertEqual(
                entry["files"],
                [
                    {
                        "path": f"{name}/{name}{suffix}",
                        "sha256": hashlib.sha256((name + suffix).encode()).hexdigest(),
                    }
                    for suffix in _SUFFIXES
                ],
            )

    def test_missing_and_empty_companions(self) -> None:
        for suffix in _SUFFIXES[1:]:
            path = self.copy / "std" / ("std" + suffix)
            with self.subTest(suffix=suffix):
                path.unlink()
                self.assertIn(path.name, self.run_checker(self.copy, success=False))
                path.touch()
                self.assertIn(path.name, self.run_checker(self.copy, success=False))
                shutil.copyfile(self.original / "std" / path.name, path)

    def test_reordered_entries_and_changed_bytes(self) -> None:
        report = self.run_checker(self.original)
        graph = json.loads(report)
        for entries in (
            graph["libraries"],
            graph["libraries"][0]["files"],
            graph["binary"]["dependencies"],
        ):
            entries.reverse()
            self.record.write_text(json.dumps(graph), encoding="utf-8")
            self.assertIn(
                "mismatch",
                self.run_checker(self.copy, "--check", self.record, success=False),
            )
            entries.reverse()
        self.record.write_text(report, encoding="utf-8")
        (self.copy / "core/core.rts").write_bytes(b"changed")
        self.assertIn(
            "mismatch",
            self.run_checker(self.copy, "--check", self.record, success=False),
        )

    def test_escaping_links_to_identical_inputs(self) -> None:
        path = self.copy / "core/core.rts"
        path.unlink()
        path.symlink_to(self.original / "core/core.rts")
        self.assertIn("core.rts", self.run_checker(self.copy, success=False))
        shutil.rmtree(self.copy / "core")
        (self.copy / "core").symlink_to(
            self.original / "core", target_is_directory=True
        )
        self.assertIn("core", self.run_checker(self.copy, success=False))

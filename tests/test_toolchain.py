import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pyrattl.toolchain import discover


class DiscoveryTests(unittest.TestCase):
    def test_missing_and_unsupported_host_are_independent(self):
        with (
            patch.dict(os.environ, PATH=""),
            patch("platform.machine", return_value="arm64"),
        ):
            report = discover()
        self.assertIsNotNone(report.unsupported_host)
        for tool in (report.rattle, report.antt, report.bazel):
            self.assertEqual(tool.status, "missing")
            self.assertIsNone(tool.path)
            self.assertIsNone(tool.version)

    def test_explicit_paths_never_fall_back(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("shutil.which", return_value=sys.executable) as which,
        ):
            missing = Path(directory) / "missing"
            report = discover(rattle=missing, antt=directory)
            which.assert_called_once_with("bazel")
            self.assertEqual(report.rattle.path, missing)
            self.assertEqual(report.rattle.status, "missing")
            self.assertEqual(report.antt.status, "unusable")
            self.assertEqual(report.bazel.path, Path(sys.executable))

    def test_no_implicit_execution(self):
        with (
            patch("shutil.which", return_value=sys.executable),
            patch("subprocess.run") as run,
        ):
            discover(antt=sys.executable, bazel=sys.executable)
            report = discover(rattle=sys.executable, probe_versions=True)
            run.assert_not_called()
        for tool in (report.rattle, report.antt, report.bazel):
            self.assertEqual(tool.status, "unknown")
            self.assertIsNone(tool.version)

    def test_probe_failures(self):
        for error, status in (
            (subprocess.TimeoutExpired("antt", 5), "unknown"),
            (PermissionError("denied"), "unusable"),
        ):
            with (
                self.subTest(error=error),
                patch("subprocess.run", side_effect=error) as run,
            ):
                tool = discover(antt=sys.executable, probe_versions=True).antt
                run.assert_called_once_with(
                    [Path(sys.executable), "--version"],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
                self.assertEqual(tool.status, status)
                self.assertIsNone(tool.version)


@unittest.skipUnless(os.name == "posix", "Fixtures use POSIX executable scripts")
class ExecutableTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        env = patch.dict(os.environ, PATH=str(self.root))
        env.start()
        self.addCleanup(env.stop)

    def executable(self, name, script):
        path = self.root / name
        path.write_text(
            '#!/bin/sh\n[ "$#" = 1 ] && [ "$1" = --version ] || exit 42\n' + script,
            encoding="utf-8",
        )
        path.chmod(0o700)
        return path

    def test_path_and_trusted_overrides(self):
        fallback = self.executable("antt", "exit 1")
        self.assertEqual(discover().antt.path, fallback)
        antt = self.executable("my antt", "echo 'antt 0.0.0 (build src-abc.bid-123)'")
        bazel = self.executable("bazel", "echo 'bazel 9.3.1'")
        report = discover(antt=str(antt), bazel=bazel, probe_versions=True)
        self.assertEqual(report.antt.path, antt)
        self.assertEqual(report.antt.status, "detected")
        self.assertEqual(report.antt.version, "0.0.0")
        self.assertEqual(report.antt.build, "src-abc.bid-123")
        self.assertEqual(report.bazel.status, "detected")
        self.assertEqual(report.bazel.version, "9.3.1")

    def test_parent_after_symlink_is_resolved_by_the_os(self):
        (self.root / "real" / "child").mkdir(parents=True)
        (self.root / "link").symlink_to(self.root / "real" / "child")
        self.executable("real/bazel", "echo 'bazel 9.3.1'")
        self.executable("bazel", "echo 'bazel 8.0.0'")
        path = self.root / "link" / ".." / "bazel"
        tool = discover(bazel=path, probe_versions=True).bazel
        self.assertEqual(tool.path, path)
        self.assertEqual(tool.version, "9.3.1")

    def test_pin_mismatch(self):
        path = self.executable("bazel", "echo 'bazel 8.0.0'")
        tool = discover(bazel=path, probe_versions=True).bazel
        self.assertEqual(tool.status, "unsupported")
        self.assertEqual(tool.version, "8.0.0")

    def test_bazelisk_symlink_is_skipped(self):
        wrapper = self.executable("bazelisk", "echo 'bazel 9.3.1'")
        path = self.root / "bazel"
        path.symlink_to(wrapper)
        with patch("subprocess.run") as run:
            tool = discover(bazel=path, probe_versions=True).bazel
            run.assert_not_called()
        self.assertEqual(tool.status, "unknown")
        self.assertIn("Bazelisk", tool.detail)

    def test_unknown_output(self):
        for script in (
            "echo 'bazel 9.3.1'; exit 1",
            "echo 'bazel 9.3.1' >&2",
            "echo 'bazel 9.3.1'; echo 'bazel 9.3.2'",
            "echo 'other 9.3.1'",
            "printf '\\377'",
            "exit 0",
        ):
            with self.subTest(script=script):
                path = self.executable("bazel", script)
                tool = discover(bazel=path, probe_versions=True).bazel
                self.assertEqual(tool.status, "unknown")
                self.assertIsNone(tool.version)

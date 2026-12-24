from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from scripts import rattle_preflight as check
finally:
    sys.path.pop(0)


class PreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "self").mkdir()
        (self.root / "self/cgroup").write_text("0::/parent/job\n")
        (self.root / "parent/job").mkdir(parents=True)
        for directory in ("parent/job", "parent", "."):
            (self.root / directory / "memory.max").write_text("max\n")
        (self.root / "cpuinfo").write_text("flags : aes avx2\nflags : avx2\n")
        (self.root / "meminfo").write_text("MemTotal: 33554432 kB\n")

    def screen(
        self, free: int = check.DISK, missing: tuple[str, ...] = ()
    ) -> list[str]:
        with (
            patch.object(sys, "platform", "linux"),
            patch("platform.machine", return_value="x86_64"),
            patch(
                "shutil.which",
                side_effect=lambda tool: None if tool in missing else sys.executable,
            ),
            patch("shutil.disk_usage", return_value=SimpleNamespace(free=free)),
            patch("subprocess.Popen", side_effect=AssertionError("tool launched")),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return check.screen(self.root, self.root, self.root)

    def test_inclusive_thresholds_and_no_probes(self) -> None:
        (self.root / "memory.max").write_text(str(32 * check.GIB))
        self.assertEqual(self.screen(), [])
        (self.root / "memory.max").unlink()
        (self.root / "cgroup.controllers").write_text("cpu memory")
        self.assertEqual(self.screen(), [])

    def test_bootstrap_and_measurement_tools(self) -> None:
        missing = ("basenc", "find", "nproc", "/bin/bash", "/usr/bin/time")
        self.assertCountEqual(
            self.screen(missing=missing),
            [f"{tool} missing or unusable" for tool in missing],
        )

    def test_small_build_mount_on_large_host(self) -> None:
        build = self.root / "build"
        build.mkdir()

        def usage(path: Path) -> SimpleNamespace:
            return SimpleNamespace(free=(6 if path == build else 100) * check.GIB)

        with (
            patch("shutil.disk_usage", side_effect=usage),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            blockers = check.screen(build, self.root, self.root)
        self.assertIn("less than 10 GB free disk", blockers)

    def test_limiting_ancestor_and_namespace_root(self) -> None:
        (self.root / "parent/memory.max").write_text(str(31 * check.GIB))
        self.assertEqual(self.screen(), ["cgroup memory limit below 32 GiB"])
        (self.root / "memory.max").write_text("0")
        self.assertEqual(check.memory_cap(self.root, self.root), 0)

    def test_hybrid_v1_memory_controller(self) -> None:
        (self.root / "self/cgroup").write_text("0::/\n3:memory:/job\n")
        (self.root / "memory/job").mkdir(parents=True)
        (self.root / "memory/job/memory.limit_in_bytes").write_text("1000")
        (self.root / "memory/memory.limit_in_bytes").write_text("500")
        self.assertEqual(check.memory_cap(self.root, self.root), 500)

    def test_unknown_limits_block(self) -> None:
        limit = self.root / "parent/job/memory.max"
        limit.write_text("bad")
        self.assertIn("cgroup memory limit unknown", self.screen()[0])
        limit.unlink()
        self.assertIn("cgroup memory limit unknown", self.screen()[0])
        (self.root / "self/cgroup").write_text("0::/../host")
        self.assertIn("cgroup memory limit unknown", self.screen()[0])

    def test_multiple_blockers(self) -> None:
        (self.root / "cpuinfo").write_text("flags : avx2\nflags : avx2fake\n")
        (self.root / "meminfo").write_text("MemTotal: 33554431 kB")
        self.assertEqual(
            self.screen(check.DISK - 1),
            [
                "AVX2 missing or unknown",
                "MemTotal below 32 GiB",
                "less than 10 GB free disk",
            ],
        )
        (self.root / "meminfo").unlink()
        (self.root / "cpuinfo").unlink()
        self.assertEqual(len(self.screen()), 2)

    def test_unsupported_platform(self) -> None:
        with (
            patch("platform.machine", return_value="aarch64"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertIn(
                "x86-64 Linux", check.screen(self.root, self.root, self.root)[0]
            )

    def test_cli_missing_tools_and_directory(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                str(ROOT / "scripts/rattle_preflight.py"),
                str(self.root / "missing"),
            ],
            check=False,
            env={**os.environ, "PATH": str(self.root)},
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        for message in (
            "disk unknown",
            "bazel missing",
            "rustup missing",
            check.PIN,
            "Available RAM",
        ):
            self.assertIn(message, result.stdout)

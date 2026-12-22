import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pyrattl._artifacts import _build_executable

_TOOL = """
from pathlib import Path
import sys

mode, name, source = sys.argv[1:]
out = Path(name)
out.unlink(missing_ok=True)
axioms = Path(name + ".axioms")
axioms.unlink(missing_ok=True)
axioms.write_bytes(b"new axioms")
Path(name + ".partial").write_bytes(b"patch")
partial = Path(name + ".1.partial")
partial.write_bytes(b"unfinished")
if mode == "missing":
    sys.exit(0)
if mode == "symlink":
    out.symlink_to(source)
elif mode == "hardlink":
    out.hardlink_to(source)
elif mode == "directory":
    out.mkdir()
else:
    partial.write_bytes(b"" if mode == "empty" else b"complete")
    partial.chmod(0o600 if mode == "plain" else 0o755)
    partial.rename(out)
if mode == "fail":
    print("compiler failed", file=sys.stderr)
    sys.exit(7)
if mode == "interrupt":
    raise KeyboardInterrupt
"""


@unittest.skipUnless(os.name == "posix", "Unix compiler executable modes")
class ArtifactTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "input"
        self.source.write_bytes(b"source")
        self.source.chmod(0o755)
        self.target = self.root / "program"
        for suffix in (".axioms", ".partial", ".0.partial", ".1.partial"):
            (self.root / ("program" + suffix)).write_bytes(suffix.encode())
        self.before = self.snapshot()

    def snapshot(self):
        return {path.name: path.read_bytes() for path in self.root.iterdir()}

    def tool(self, output, mode="success"):
        self.assertEqual(output.parent.parent, self.root)
        self.assertEqual(output.parent.stat().st_mode & 0o077, 0)
        self.assertFalse(output.exists())
        return subprocess.run(
            [sys.executable, "-I", "-c", _TOOL, mode, output, self.source],
            check=False,
            capture_output=True,
            timeout=5,
        )

    def build(self, invoke):
        return _build_executable(self.target, inputs=[self.source], invoke=invoke)

    def test_success_preserves_mode_and_neighbors(self):
        result = self.build(self.tool)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.snapshot(), self.before | {"program": b"complete"})
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o755)
        self.assertEqual(self.target.stat().st_nlink, 1)

    def test_failure_or_interruption_never_publishes(self):
        for mode in ("fail", "interrupt"):
            with (
                self.subTest(mode=mode),
                self.assertRaises(subprocess.CalledProcessError) as caught,
            ):
                self.build(lambda output, mode=mode: self.tool(output, mode))
            if mode == "fail":
                self.assertEqual(caught.exception.stderr, b"compiler failed\n")
            self.assertEqual(self.snapshot(), self.before)

        def interrupted(output):
            self.tool(output)
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.build(interrupted)
        self.assertEqual(self.snapshot(), self.before)

    def test_success_requires_complete_independent_file(self):
        for mode in ("missing", "symlink", "hardlink", "directory", "empty", "plain"):
            with (
                self.subTest(mode=mode),
                self.assertRaises((FileNotFoundError, ValueError)),
            ):
                self.build(lambda output, mode=mode: self.tool(output, mode))
            self.assertEqual(self.snapshot(), self.before)

    def test_collisions_rejected_before_invocation(self):
        def unexpected(output):
            self.fail(f"unexpected compiler invocation for {output}")

        self.target.write_bytes(b"previous build")
        child = self.root / "sub"
        child.mkdir()
        link = self.root / "link"
        link.symlink_to(self.source)
        dangling = self.root / "dangling"
        dangling.symlink_to(self.root / "absent")
        hard = self.root / "hard"
        hard.hardlink_to(self.source)
        alias = Path(os.path.relpath(child)) / ".." / self.source.name
        for path in (self.target, self.source, alias, link, dangling, hard, child):
            with self.subTest(path=path), self.assertRaises(FileExistsError):
                _build_executable(path, inputs=[self.source], invoke=unexpected)
        self.assertEqual(self.target.read_bytes(), b"previous build")
        self.assertEqual(self.source.read_bytes(), b"source")
        self.assertTrue(hard.samefile(self.source))
        self.assertEqual(link.readlink(), self.source)
        self.assertEqual(dangling.readlink(), self.root / "absent")

    def test_replaced_stage_is_neither_published_nor_removed(self):
        moved = self.root / "moved"
        replacement = self.root / "replacement"
        replacement.mkdir()
        marker = replacement / "program"
        marker.write_bytes(b"unrelated")
        marker.chmod(0o755)

        def swap(output):
            result = self.tool(output)
            output.parent.rename(moved)
            replacement.rename(output.parent)
            return result

        with self.assertRaisesRegex(OSError, "staging directory changed"):
            self.build(swap)
        self.assertFalse(self.target.exists())
        (stage,) = self.root.glob(".pyrattl-*")
        self.assertEqual((stage / "program").read_bytes(), b"unrelated")

    def test_missing_input_fails_before_staging(self):
        with self.assertRaises(FileNotFoundError):
            _build_executable(self.target, inputs=[self.target], invoke=self.tool)
        self.assertEqual(self.snapshot(), self.before)

    def test_late_collision_and_unsupported_link_fail_closed(self):
        def race(output):
            result = self.tool(output)
            self.target.write_bytes(b"another writer")
            return result

        with (
            patch("pyrattl._artifacts.os.link", side_effect=OSError("unsupported")),
            self.assertRaisesRegex(OSError, "unsupported"),
        ):
            self.build(self.tool)
        self.assertEqual(self.snapshot(), self.before)
        with self.assertRaises(FileExistsError):
            self.build(race)
        self.assertEqual(self.snapshot(), self.before | {"program": b"another writer"})

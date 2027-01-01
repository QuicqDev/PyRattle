import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

# Isolated installed-wheel discovery omits the checkout.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from integration.trial_workspace import Mutation, trial_workspace
finally:
    sys.path.pop(0)


SOURCE = Path("src/lib.rt")
SEED = b"fn same() { 1 }\nfn sample() { 1 }\n"
EDIT = SEED.replace(b"1", b"2", 1)

# Model stale selection only when reusing state after editing same.
LAUNCHER = r"""
import sys
from pathlib import Path

state = Path(sys.argv[2].split("=", 2)[2])
prefix = sys.argv[-1]
assert sys.argv[3:-1] == ["//:edited.dev", "--", "--only"]
cache = state / "theorem.cache"
cache.mkdir(exist_ok=True)
entry = cache / "entry"
stale = entry.exists() and prefix == "same" and b"2" in Path("src/lib.rt").read_bytes()
entry.touch()
(state / "lock").touch()
(state / "logic").write_bytes(b"fixture")
if stale:
    print("error: no function's name starts with `same`", file=sys.stderr)
    sys.exit(1)
print(prefix)
"""


class TrialWorkspaceTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name)
        (self.source / "src").mkdir()
        (self.source / SOURCE).write_bytes(SEED)
        (self.source / "config").write_bytes(b"original")
        (self.source / "unrelated").write_bytes(b"excluded")
        launcher = self.source / "bazel"
        launcher.write_text(f"#!{sys.executable}\n" + LAUNCHER)
        launcher.chmod(0o700)
        self.original = self.snapshot()

    def snapshot(self):
        return {
            path.relative_to(self.source): (
                path.stat().st_mode,
                path.stat().st_mtime_ns,
                path.read_bytes() if path.is_file() else None,
            )
            for path in self.source.rglob("*")
        }

    def workspace(self):
        return trial_workspace(
            self.source, "//:edited", bazel="bazel", inputs=[SOURCE, "config"]
        )

    def test_selection_and_differences_across_edits(self) -> None:
        with self.workspace() as workspace:
            self.assertFalse((workspace.root / "unrelated").exists())
            seed = workspace.compare(prefix="same")
            self.assertEqual(seed.diagnostics, ())
            self.assertEqual(seed.differences, ())
            change = workspace.edit(SOURCE, EDIT)
            self.assertEqual(
                change,
                Mutation(SOURCE, sha256(SEED).hexdigest(), sha256(EDIT).hexdigest()),
            )
            pair = workspace.compare(prefix="same")
            self.assertEqual(pair.repeated.command.cwd, workspace.root)
            self.assertEqual(pair.fresh.command.cwd, workspace.root)
            self.assertEqual(
                dict(pair.input_sha256)[workspace.root / SOURCE], change.after_sha256
            )
            self.assertEqual(pair.repeated.matching_functions, ())
            self.assertIsNone(pair.fresh.matching_functions)
            self.assertEqual(pair.diagnostics, ("repeated: exit 1",))
            self.assertEqual(
                pair.differences,
                ("returncode", "stdout", "stderr", "matching_functions"),
            )
            other = workspace.compare(prefix="sample")
            self.assertEqual(other.repeated.command.stdout, b"sample\n")
            self.assertEqual(other.differences, ())
            self.assertEqual(other.diagnostics, ())
            restored = workspace.edit(SOURCE, SEED)
            self.assertEqual(restored.before_sha256, change.after_sha256)
            self.assertEqual(restored.after_sha256, change.before_sha256)
            self.assertEqual(
                workspace.compare(prefix="same").input_sha256, seed.input_sha256
            )
        self.assertEqual(workspace.history, [change, restored])
        self.assertFalse(workspace.root.exists())
        self.assertEqual(self.snapshot(), self.original)

    def test_failure_between_edits_discards_copy(self) -> None:
        for failure in (RuntimeError, KeyboardInterrupt):
            with self.subTest(failure=failure):
                with self.assertRaises(failure), self.workspace() as workspace:
                    first = workspace.edit(SOURCE, EDIT)
                    second = workspace.edit("config", b"changed")
                    self.assertEqual((workspace.root / SOURCE).read_bytes(), EDIT)
                    self.assertEqual(self.snapshot(), self.original)
                    raise failure()
                self.assertFalse(workspace.root.exists())
                self.assertEqual(workspace.history, [first, second])
                self.assertEqual(self.snapshot(), self.original)
                with self.workspace() as retry:
                    self.assertEqual((retry.root / SOURCE).read_bytes(), SEED)
                    self.assertEqual((retry.root / "config").read_bytes(), b"original")

    def test_interrupted_replacement_keeps_last_completed_edit(self) -> None:
        with self.workspace() as workspace:
            first = workspace.edit(SOURCE, EDIT)
            with (
                patch.object(Path, "replace", side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                workspace.edit(SOURCE, SEED)
            self.assertEqual(workspace.history, [first])
            self.assertEqual((workspace.root / SOURCE).read_bytes(), EDIT)
            self.assertEqual(
                list((workspace.root / "src").iterdir()), [workspace.root / SOURCE]
            )
        self.assertFalse(workspace.root.exists())
        self.assertEqual(self.snapshot(), self.original)

    def test_rejects_escapes_and_links(self) -> None:
        (self.source / "alias").symlink_to(
            self.source / "src", target_is_directory=True
        )
        for path in ("../config", self.source / SOURCE, "alias/lib.rt"):
            with (
                self.subTest(path=path),
                self.assertRaises(ValueError),
                trial_workspace(self.source, "//:edited", bazel="bazel", inputs=[path]),
            ):
                self.fail("accepted unsafe input")
        with self.workspace() as workspace:
            for path in ("../config", self.source / SOURCE, "unrelated"):
                with self.assertRaises(ValueError):
                    workspace.edit(path, EDIT)
            copy = workspace.root / SOURCE
            copy.unlink()
            copy.symlink_to(self.source / SOURCE)
            with self.assertRaises(ValueError):
                workspace.edit(SOURCE, EDIT)
            self.assertEqual(workspace.history, [])
        self.assertEqual((self.source / SOURCE).read_bytes(), SEED)

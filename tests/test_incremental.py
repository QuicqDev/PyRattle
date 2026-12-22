import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pyrattl.incremental import check_incremental
from pyrattl.project import Project


class SelectionTests(unittest.TestCase):
    def test_invalid_selection_never_launches(self) -> None:
        project = Project(".")
        with patch.object(project, "invoke") as invoke:
            for target in ("--help", "//...", "//pkg:all", "//pkg:name --flag"):
                with self.subTest(target=target), self.assertRaises(ValueError):
                    check_incremental(project, target)
            for prefix in ("", "--trial", "-x", "a b", "x\n", "a\0", "*", "a/b", "x;y"):
                with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                    check_incremental(project, "//:lib", prefix=prefix)
            invoke.assert_not_called()


@unittest.skipUnless(os.name == "posix", "fake Bazel uses a shebang")
class TrialTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bazel = self.root / "fake bazel"
        self.bazel.write_text(
            f"#!{sys.executable}\n"
            r"""
import sys
from pathlib import Path

with open("calls", "a") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\n")
for name in ("source", "dependency", "configuration"):
    sys.stdout.buffer.write(Path(name).read_bytes())
sys.stderr.buffer.write(Path("diagnostic").read_bytes())
sys.exit(int(Path("status").read_text()))
"""
        )
        self.bazel.chmod(0o700)
        for name in ("source", "dependency", "configuration"):
            (self.root / name).write_bytes(b"0")
        (self.root / "diagnostic").write_bytes(b"\xffcache hit\n")
        (self.root / "status").write_text("0")
        self.project = Project(self.root, bazel=self.bazel)

    def test_unfiltered_trial(self) -> None:
        trial = check_incremental(self.project, "//:lib")
        self.assertEqual(trial.command.argv, (str(self.bazel), "run", "//:lib.dev"))
        self.assertIsNone(trial.prefix)
        self.assertIsNone(trial.matching_functions)
        self.assertEqual(trial.command.stderr, b"\xffcache hit\n")
        self.assertEqual(trial.command.returncode, 0)

    def test_selected_trial_and_candidate_inventory(self) -> None:
        trial = check_incremental(self.project, "//pkg:lib", prefix="io-read")
        self.assertEqual(trial.target, "//pkg:lib")
        self.assertEqual(trial.prefix, "io-read")
        self.assertEqual(
            (self.root / "calls").read_text(), "run //pkg:lib.dev -- --only io-read\n"
        )
        self.assertEqual(
            trial.matching_candidates(["io-read", "io-write", "io-read_all"]),
            ("io-read", "io-read_all"),
        )
        self.assertIsNone(trial.matching_functions)

    def test_no_match_requires_exact_failed_diagnostic(self) -> None:
        message = b"error: no function's name starts with `lost`\n"
        (self.root / "diagnostic").write_bytes(message)
        trial = check_incremental(self.project, "//:lib", prefix="lost")
        self.assertIsNone(trial.matching_functions)
        (self.root / "status").write_text("1")
        other = check_incremental(self.project, "//:lib", prefix="lo")
        self.assertIsNone(other.matching_functions)
        failed = check_incremental(self.project, "//:lib", prefix="lost")
        self.assertEqual(failed.matching_functions, ())
        self.assertEqual(failed.command.returncode, 1)
        self.assertEqual(failed.command.stderr, message)

    def test_every_request_runs_again(self) -> None:
        def run(prefix: str) -> bytes:
            return check_incremental(
                self.project, "//:lib", prefix=prefix
            ).command.stdout

        self.assertEqual(run("read"), b"000")
        self.assertEqual(run("read"), b"000")
        for name, expected in (
            ("source", b"100"),
            ("dependency", b"110"),
            ("configuration", b"111"),
        ):
            (self.root / name).write_bytes(b"1")
            self.assertEqual(run("read"), expected)
        result = run("write")
        fresh = Project(self.root, bazel=self.bazel)
        self.assertEqual(
            result, check_incremental(fresh, "//:lib", prefix="write").command.stdout
        )
        self.assertEqual(
            (self.root / "calls").read_text().splitlines(),
            ["run //:lib.dev -- --only read"] * 5
            + ["run //:lib.dev -- --only write"] * 2,
        )

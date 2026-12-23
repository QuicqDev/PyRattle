import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pyrattl.incremental import IncrementalTrials, check_incremental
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
        self.assertEqual(result, b"111")
        self.assertEqual(
            (self.root / "calls").read_text().splitlines(),
            ["run //:lib.dev -- --only read"] * 5 + ["run //:lib.dev -- --only write"],
        )


@unittest.skipUnless(os.name == "posix", "fake Bazel uses a shebang")
class ComparisonTests(unittest.TestCase):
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

run, option, target, separator, only, prefix = sys.argv[1:]
assert (run, target, separator, only) == ("run", "//:lib.dev", "--", "--only")
assert option.startswith("--run_env=RATTLE_DEV_STATE=")
state = Path(option.split("=", 2)[2])
assert state.is_absolute() and state.is_dir()
folder = state / "theorem.cache"
folder.mkdir(exist_ok=True)
cache = folder / "entry"
with open("calls", "a") as calls:
    print(state, int(cache.exists()), sep="|", file=calls)
mode = Path("mode").read_text()
if mode != "partial":
    (state / "lock").touch()
    stale_logic = mode == "logic" and cache.exists()
    (state / "logic").write_bytes(b"old" if stale_logic else b"hashes")
if mode == "no-tests":
    print("lib has no tests to prove.")
    sys.exit(0)
current = prefix.encode() + b":" + b"".join(
    Path(name).read_bytes() for name in ("source", "dependency", "config", "tool")
)
if not cache.exists() or mode != "stale" and cache.read_bytes() != current:
    cache.write_bytes(current)
value = cache.read_bytes()
if mode == "empty":
    cache.unlink()
if mode == "edit":
    Path("source").write_bytes(b"x")
if value.startswith(b"lost:"):
    sys.stderr.buffer.write(b"error: no function's name starts with `lost`\n")
    sys.exit(1)
sys.stdout.buffer.write(value)
sys.stderr.buffer.write(b"\xffdiagnostic\n")
"""
        )
        self.bazel.chmod(0o700)
        self.inputs = ("source", "dependency", "config", "tool")
        for name in self.inputs:
            (self.root / name).write_bytes(b"0")
        self.mode = self.root / "mode"
        self.mode.write_text("normal")
        self.project = Project(self.root, bazel=self.bazel)
        self.session = IncrementalTrials(self.project, "//:lib", inputs=self.inputs)

    def test_unchanged_edits_and_selection_against_empty_state(self) -> None:
        with self.session as trials:
            first = trials.compare(prefix="read")
            self.assertEqual(first.repeated.command.stdout, b"read:0000")
            self.assertEqual(first.differences, ())
            again = trials.compare(prefix="read")
            self.assertEqual(again.input_sha256, first.input_sha256)
            self.assertEqual(again.differences, ())
            previous = again
            for name, expected in zip(
                self.inputs, (b"1000", b"1100", b"1110", b"1111"), strict=True
            ):
                (self.root / name).write_bytes(b"1")
                pair = trials.compare(prefix="read")
                self.assertNotEqual(pair.input_sha256, previous.input_sha256)
                self.assertEqual(pair.repeated.command.stdout, b"read:" + expected)
                self.assertEqual(pair.fresh.command.stderr, b"\xffdiagnostic\n")
                self.assertEqual(pair.differences, ())
                self.assertEqual(pair.diagnostics, ())
                previous = pair
            self.bazel.write_bytes(self.bazel.read_bytes() + b"\n# updated launcher\n")
            changed = trials.compare(prefix="read")
            self.assertNotEqual(changed.input_sha256, previous.input_sha256)
            self.assertEqual(changed.differences, ())
            selected = trials.compare(prefix="write")
            self.assertEqual(selected.repeated.command.stdout, b"write:1111")
            self.assertEqual(selected.fresh.prefix, "write")
            self.assertIsNone(selected.fresh.matching_functions)
            self.assertEqual(selected.differences, ())
            calls = (self.root / "calls").read_text().splitlines()
            paths = [Path(line.split("|")[0]) for line in calls]
            self.assertEqual(len(calls), 16)
            self.assertEqual(len(set(paths[::2])), 1)
            self.assertEqual([line[-1] for line in calls], ["0", "0"] + ["1", "0"] * 7)
            self.assertTrue(paths[0].exists())
            self.assertTrue(all(not path.exists() for path in paths[1::2]))
        self.assertFalse(paths[0].exists())

    def test_stale_output_and_no_match_are_visible(self) -> None:
        with self.session as trials:
            trials.compare(prefix="read")
            self.mode.write_text("stale")
            (self.root / "dependency").write_bytes(b"1")
            pair = trials.compare(prefix="read")
            self.assertEqual(pair.differences, ("stdout",))
            self.assertEqual(pair.repeated.command.stdout, b"read:0000")
            self.assertEqual(pair.fresh.command.stdout, b"read:0100")
            lost = trials.compare(prefix="lost")
            self.assertEqual(
                lost.differences,
                ("returncode", "stdout", "stderr", "matching_functions"),
            )
            self.assertEqual(lost.fresh.matching_functions, ())
            self.assertIsNone(lost.repeated.matching_functions)
            self.assertEqual(lost.diagnostics, ("fresh: exit 1",))
            self.mode.write_text("normal")
            both = trials.compare(prefix="lost")
            self.assertEqual(both.differences, ())
            self.assertEqual(both.diagnostics, ("repeated: exit 1", "fresh: exit 1"))

    def test_partial_state_and_input_drift_even_when_streams_agree(self) -> None:
        with self.session as trials:
            self.mode.write_text("partial")
            partial = trials.compare(prefix="read")
            self.assertEqual(partial.differences, ())
            self.assertEqual(len(partial.diagnostics), 2)
            self.assertIn("missing .dev state", partial.diagnostics[0])
            self.mode.write_text("empty")
            empty = trials.compare(prefix="read")
            self.assertEqual(len(empty.diagnostics), 2)
            self.assertIn("empty .dev theorem cache", empty.diagnostics[0])
            self.mode.write_text("edit")
            drift = trials.compare(prefix="read")
            self.assertIn("input changed", drift.diagnostics[0])
            self.assertIn("source", drift.diagnostics[0])

    def test_equal_output_can_hide_logic_mismatch_or_no_tests(self) -> None:
        with self.session as trials:
            trials.compare(prefix="read")
            self.mode.write_text("logic")
            pair = trials.compare(prefix="read")
            self.assertEqual(pair.differences, ())
            self.assertIn("logic hashes differ", pair.diagnostics[0])
            self.mode.write_text("no-tests")
            empty = trials.compare(prefix="read")
            self.assertEqual(empty.differences, ())
            self.assertEqual(len(empty.diagnostics), 2)
            self.assertIn("no tests to prove", empty.diagnostics[0])

    def test_requires_session_selection_and_readable_inputs(self) -> None:
        with self.assertRaises(RuntimeError):
            self.session.compare(prefix="read")
        with self.assertRaises(ValueError):
            IncrementalTrials(self.project, "//:lib", inputs=[])
        with self.session as trials:
            with self.assertRaises(ValueError):
                trials.compare(prefix="--all")
            (self.root / "source").unlink()
            with self.assertRaises(ValueError):
                trials.compare(prefix="read")
        self.assertFalse((self.root / "calls").exists())


@unittest.skipUnless(os.name == "posix", "fake Bazel uses a shebang")
class IntegrationTests(unittest.TestCase):
    def test_matrix_and_diagnostic_mismatch(self) -> None:
        import json
        import runpy
        from contextlib import redirect_stdout
        from io import StringIO

        script = Path(__file__).resolve().parents[1] / "integration/incremental_run.py"
        run = runpy.run_path(str(script))["run"]
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            root = Path(directory)
            for name in (
                "build/rattle",
                "bazel/dev.bzl",
                ".bazelrc",
                "tests/prover/dev/proofs/Lib.antt",
            ):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
            alternate = root / "alternate"
            alternate.write_bytes(b"other")
            bazel = root / "fake bazel"
            bazel.write_text(
                f"#!{sys.executable}\n"
                r"""
import sys
from pathlib import Path

args = sys.argv[1:]
assert args.pop(0) == "run"
if args[0].startswith("--//bazel:rattle="):
    tool = args.pop(0).split("=//")[1].split(":")[0]
    assert (Path(tool) / "input").read_bytes() == b"other"
    Path("switched").touch()
option, target, separator, only, prefix = args
assert (separator, only) == ("--", "--only")
package = Path(target[2:].split(":")[0])
state = Path(option.split("=", 2)[2])
(state / "lock").touch()
(state / "logic").write_bytes(b"hashes")
cache = state / "theorem.cache"
cache.mkdir(exist_ok=True)
(cache / "entry").touch()
print("INFO: " + str(state), file=sys.stderr)
if prefix == "absent":
    print("error: no function's name starts with `absent`", file=sys.stderr)
    sys.exit(1)
if prefix != "sample" and any(
    "{ 2 }" in (path / "src/lib.rt").read_text() for path in (package, package / "dep")
):
    print("error: `same` has goals", file=sys.stderr)
    if Path("stale").exists() and state.name == "repeated":
        print("stale detail", file=sys.stderr)
    sys.exit(1)
if Path("false-success").exists():
    print("error: unexpected diagnostic", file=sys.stderr)
print(f"edited passes its trial, given --only {prefix}.")
"""
            )
            bazel.chmod(0o700)
            report = root / "report"
            run(root, bazel, report, alternate)
            self.assertTrue((root / "switched").exists())
            self.assertEqual(len(list(report.iterdir())), 12)
            missing = json.loads((report / "missing/comparison.json").read_text())
            self.assertEqual(missing["fresh"]["matching_functions"], [])
            self.assertEqual(missing["differences"], ["stderr"])
            (root / "stale").touch()
            with self.assertRaisesRegex(RuntimeError, "Unexpected trial diagnostics"):
                run(root, bazel, root / "failed", None)
            self.assertIn(
                b"stale detail", (root / "failed/source/repeated.stderr").read_bytes()
            )
            (root / "false-success").touch()
            with self.assertRaisesRegex(RuntimeError, "Unexpected trial diagnostics"):
                run(root, bazel, root / "unexpected", None)
            self.assertTrue((root / "unexpected/seed/comparison.json").is_file())
            self.assertEqual(list(root.glob("pyrattl_*")), [])

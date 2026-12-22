import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from pyrattl.project import Project
from pyrattl.testing import TestResult, test

_TARGET = "//pkg:checks"
_FLAG = "--build_event_json_file="


def _event(
    status: str,
    *,
    label: str = _TARGET,
    runs: object = 1,
    cached: object = 0,
    last: bool = True,
) -> str:
    return (
        json.dumps(
            {
                "id": {"testSummary": {"label": label}},
                "testSummary": {
                    "overallStatus": status,
                    "totalRunCount": runs,
                    "totalNumCached": cached,
                },
                "lastMessage": last,
            }
        )
        + "\n"
    )


@unittest.skipUnless(os.name == "posix", "fake Bazel uses a shebang")
class BazelTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bazel = self.root / "fake bazel"
        self.bazel.write_text(
            f"""#!{sys.executable}
import sys
from pathlib import Path
_, action, flag, separator, label = sys.argv
assert action == 'test' and separator == '--'
assert flag.startswith({_FLAG!r})
path = Path(flag.removeprefix({_FLAG!r}))
assert path.is_absolute() and not path.exists()
assert path.parent.stat().st_mode & 0o077 == 0
if Path('report').exists():
    path.write_bytes(Path('report').read_bytes())
sys.stdout.buffer.write(b'PASSED\\xff')
sys.stderr.buffer.write(b'error\\xfe')
sys.exit(int(Path('exit').read_text()))
""",
            encoding="utf-8",
        )
        self.bazel.chmod(0o700)

    def run_fake(
        self,
        report: str | None,
        code: int = 0,
        root: Path | None = None,
        target: str = _TARGET,
    ) -> TestResult:
        workspace = root or self.root
        (workspace / "exit").write_text(str(code))
        fixture = workspace / "report"
        if report is None:
            fixture.unlink(missing_ok=True)
        else:
            fixture.write_text(report, encoding="utf-8")
        result = test(Project(workspace, bazel=self.bazel), target)
        self.assertEqual(result.target, target)
        self.assertEqual(result.command.argv[-1], target)
        self.assertEqual(result.command.cwd, workspace)
        self.assertEqual(result.command.returncode, code)
        self.assertEqual(result.command.stdout, b"PASSED\xff")
        self.assertEqual(result.command.stderr, b"error\xfe")
        path = Path(result.command.argv[2].removeprefix(_FLAG))
        self.assertFalse(path.parent.exists())
        return result

    def test_isolated_invocations(self) -> None:
        before = Path.cwd()
        other = self.root / "other workspace"
        other.mkdir()
        good = self.run_fake(
            _event("FAILED", label="//:other", last=False) + _event("PASSED")
        )
        self.assertEqual(good.status, "passed")
        missing = self.run_fake(None, root=other, target="//:checks")
        self.assertEqual(missing.status, "missing")
        self.assertNotEqual(good.command.argv[2], missing.command.argv[2])
        self.assertEqual(Path.cwd(), before)

    def test_cache(self) -> None:
        result = self.run_fake(_event("PASSED", runs=2, cached=1))
        self.assertEqual(result.status, "cached")
        self.assertEqual((result.total_runs, result.cached_runs), (2, 1))
        self.assertEqual(self.run_fake(_event("FAILED", cached=1), 3).status, "failed")

    def test_build_failure_without_test_summary(self) -> None:
        report = json.dumps(
            {
                "id": {"targetSummary": {"label": _TARGET}},
                "targetSummary": {"overallTestStatus": "FAILED_TO_BUILD"},
                "lastMessage": True,
            }
        )
        self.assertEqual(self.run_fake(report, 1).status, "build_failed")
        conflict = _event("PASSED", last=False) + report
        self.assertEqual(self.run_fake(conflict).status, "indeterminate")

    def test_outcomes(self) -> None:
        for raw, code, status in [
            ("FAILED", 3, "failed"),
            ("FAILED_TO_BUILD", 1, "build_failed"),
            ("TIMEOUT", 3, "timeout"),
            ("FLAKY", 0, "flaky"),
            ("REMOTE_FAILURE", 1, "indeterminate"),
            ("PASSED", 1, "indeterminate"),
            ("UNKNOWN", 0, "indeterminate"),
        ]:
            with self.subTest(raw=raw):
                result = self.run_fake(_event(raw), code)
                self.assertEqual(result.status, status)
                self.assertEqual(result.overall_status, raw)

    def test_missing_or_unreliable_evidence(self) -> None:
        for report in ("", _event("PASSED", label="//:elsewhere")):
            self.assertEqual(self.run_fake(report).status, "missing")
        for report in (
            _event("PASSED", last=False),
            _event("PASSED", last=False) + "{",
            _event("PASSED", last=False) + _event("PASSED"),
            _event("PASSED").replace('"id":', '"id": {}, "id":'),
            _event("PASSED").replace('"id": {', '"id": {"other": {}, '),
            _event("PASSED", runs=0),
            _event("PASSED", cached=True),
            _event("PASSED", cached=2),
            "[]",
            '{"id":null}',
        ):
            with self.subTest(report=report):
                self.assertEqual(self.run_fake(report).status, "indeterminate")

    def test_invalid_selection_before_tool_lookup(self) -> None:
        with self.assertRaisesRegex(ValueError, "target"):
            test(Project(self.root), "--test_arg=unsafe")

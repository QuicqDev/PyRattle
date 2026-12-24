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


_INVOCATION = "--invocation_id="
_UUID = "REPLACE_UUID"


def _report(
    status: str = "PASSED",
    *,
    label: str = _TARGET,
    runs: object = 1,
    cached: object = 0,
    code: int = 0,
    configuration: str = "abc123",
    target_status: str | None = None,
    omit_summary: bool = False,
    success: bool = True,
) -> str:
    target = {"label": label, "configuration": {"id": configuration}}
    events: list[dict[str, object]] = []

    def emit(kind: str, identity: object, field: str, payload: object) -> None:
        events.append({"id": {kind: identity}, field: payload})

    emit("started", {}, "started", {"uuid": _UUID, "command": "test"})
    emit("targetCompleted", target, "completed", {"success": success})
    if not omit_summary:
        emit(
            "testSummary",
            target,
            "testSummary",
            {"overallStatus": status, "totalRunCount": runs, "totalNumCached": cached},
        )
    if target_status is not None:
        emit(
            "targetSummary",
            target,
            "targetSummary",
            {"overallBuildSuccess": success, "overallTestStatus": target_status},
        )
    exit_code: dict[str, object] = {
        "name": {0: "SUCCESS", 1: "BUILD_FAILURE", 3: "TESTS_FAILED"}[code]
    }
    if code:
        exit_code["code"] = code
    emit("buildFinished", {}, "finished", {"exitCode": exit_code})
    emit("buildToolLogs", {}, "buildToolLogs", {})
    events[0]["children"] = [events[1]["id"], events[-2]["id"]]
    events[1]["children"] = [event["id"] for event in events[2:-2]]
    events[-2]["children"] = [events[-1]["id"]]
    events[-1]["lastMessage"] = True
    return "".join(json.dumps(event) + "\r\n" for event in events)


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
from uuid import UUID
_, action, invocation, flag, separator, label = sys.argv
assert invocation.startswith({_INVOCATION!r})
uuid = invocation.removeprefix({_INVOCATION!r})
assert UUID(uuid).version == 4
assert action == 'test' and separator == '--'
assert flag.startswith({_FLAG!r})
path = Path(flag.removeprefix({_FLAG!r}))
assert path.is_absolute() and not path.exists()
assert path.parent.stat().st_mode & 0o077 == 0
if Path('report').exists():
    path.write_bytes(Path('report').read_bytes().replace(b'{_UUID}', uuid.encode()))
sys.stdout.buffer.write(b'PASSED\\xff')
sys.stderr.buffer.write(b'error\\xfe')
sys.exit(int(Path('exit').read_text()))
""",
            encoding="utf-8",
        )
        self.bazel.chmod(0o700)

    def run_fake(
        self,
        report: str | bytes | None,
        code: int = 0,
        root: Path | None = None,
        target: str = _TARGET,
    ) -> TestResult:
        workspace = root or self.root
        (workspace / "exit").write_text(str(code))
        fixture = workspace / "report"
        raw = report.encode() if isinstance(report, str) else report
        if raw is None:
            fixture.unlink(missing_ok=True)
        else:
            fixture.write_bytes(raw)
        result = test(Project(workspace, bazel=self.bazel), target)
        self.assertEqual(result.target, target)
        self.assertEqual(result.command.argv[-1], target)
        self.assertEqual(result.command.cwd, workspace)
        self.assertEqual(result.command.returncode, code)
        self.assertEqual(result.command.stdout, b"PASSED\xff")
        self.assertEqual(result.command.stderr, b"error\xfe")
        self.assertEqual(result.command.argv[2], _INVOCATION + result.invocation)
        self.assertEqual(
            result.events,
            (raw or b"").replace(_UUID.encode(), result.invocation.encode()),
        )
        path = Path(result.command.argv[3].removeprefix(_FLAG))
        self.assertFalse(path.parent.exists())
        return result

    def test_isolated_invocations(self) -> None:
        before = Path.cwd()
        other = self.root / "other workspace"
        other.mkdir()
        good = self.run_fake(_report(target_status="PASSED"))
        self.assertEqual(good.status, "passed")
        self.assertEqual(good.configuration, "abc123")
        missing = self.run_fake(None, root=other, target="//:checks")
        self.assertEqual(missing.status, "missing")
        self.assertNotEqual(good.invocation, missing.invocation)
        self.assertNotEqual(good.command.argv[3], missing.command.argv[3])
        self.assertEqual(Path.cwd(), before)

    def test_cache(self) -> None:
        result = self.run_fake(_report(runs=2, cached=1))
        self.assertEqual(result.status, "cached")
        self.assertEqual((result.total_runs, result.cached_runs), (2, 1))
        self.assertEqual(
            self.run_fake(_report("FAILED", cached=1, code=3), 3).status, "failed"
        )

    def test_build_failure_without_test_summary(self) -> None:
        report = _report(target_status="FAILED_TO_BUILD", omit_summary=True, code=1)
        self.assertEqual(self.run_fake(report, 1).status, "build_failed")

    def test_outcomes(self) -> None:
        for raw, code, status in [
            ("FAILED", 3, "failed"),
            ("FAILED_TO_BUILD", 1, "build_failed"),
            ("TIMEOUT", 3, "timeout"),
            ("FLAKY", 0, "flaky"),
            ("REMOTE_FAILURE", 1, "indeterminate"),
            ("PASSED", 1, "indeterminate"),
            ("FAILED", 0, "indeterminate"),
            ("TIMEOUT", 1, "indeterminate"),
            ("FAILED_TO_BUILD", 0, "indeterminate"),
            ("FLAKY", 3, "indeterminate"),
            ("UNKNOWN", 0, "indeterminate"),
        ]:
            with self.subTest(raw=raw, code=code):
                result = self.run_fake(_report(raw, code=code), code)
                self.assertEqual(result.status, status)
                self.assertEqual(result.overall_status, raw)

    def test_missing_or_unreliable_evidence(self) -> None:
        for report in ("", _report(label="//:elsewhere"), _report(omit_summary=True)):
            self.assertEqual(self.run_fake(report).status, "missing")
        valid = _report()
        for report in (
            valid.replace(_UUID, "another"),
            valid.replace('"command": "test"', '"command": "build"'),
            valid.replace('"lastMessage": true', '"lastMessage": false'),
            valid.replace('"name": "SUCCESS"', '"name": "TESTS_FAILED"'),
            valid.replace('"exitCode":', '"overallSuccess": false, "exitCode":'),
            valid.replace('"name": "SUCCESS"', '"name": "SUCCESS", "code": false'),
            valid.replace('"id":', '"id": {}, "id":'),
            valid.replace('"id": {', '"id": {"other": {}, '),
            valid.replace(
                '"testSummary": {"overallStatus"', '"aborted": {"overallStatus"'
            ),
            valid.replace(
                '"overallStatus":', '"overallStatus": "FAILED", "overallStatus":'
            ),
            valid.replace('"exitCode":', '"failureDetail": {}, "exitCode":'),
            valid.replace('"success": true', '"success": true, "failureDetail": {}'),
            valid.replace('"overallStatus":', '"failed": [{}], "overallStatus":'),
            valid + "{",
            valid + valid,
            valid.encode() + b"\xff",
            _report(code=3),
            _report(success=False),
            valid.replace(
                '"targetCompleted": {', '"targetCompleted": {"aspect": "lint", '
            ),
            valid.replace(
                '"testSummary": {"label"', '"testSummary": {"aspect": "lint", "label"'
            ),
            valid.replace('"configuration": {"id": "abc123"}', '"configuration": {}'),
            _report(target_status="PASSED").replace(
                '"overallBuildSuccess": true', '"overallBuildSuccess": false'
            ),
            _report(configuration="none"),
            _report(configuration=""),
            _report(target_status="FAILED"),
            _report(runs=0),
            _report(runs=2**31),
            _report(cached=True),
            _report(cached=2),
            "[]",
            '{"id":null}',
        ):
            with self.subTest(report=report):
                self.assertEqual(self.run_fake(report).status, "indeterminate")

    def test_other_target_does_not_override_selected_test(self) -> None:
        start, completed, summary, finish, logs = _report().splitlines(keepends=True)
        _, other, failed, _, _ = _report("FAILED", label="//pkg:other").splitlines(
            keepends=True
        )
        root = json.loads(start)
        root["children"].append(json.loads(other)["id"])
        report = (
            json.dumps(root)
            + "\n"
            + other
            + failed
            + completed
            + summary
            + finish
            + logs
        )
        self.assertEqual(self.run_fake(report).status, "passed")

    def test_invalid_attempt_cannot_support_cached_pass(self) -> None:
        for key, value in (("run", False), ("attempt", 0), ("shard", -1), ("run", "1")):
            with self.subTest(key=key, value=value):
                events = [json.loads(line) for line in _report(cached=1).splitlines()]
                target = events[2]["id"]["testSummary"]
                attempt: dict[str, object] = dict(target, run=1, shard=1, attempt=1)
                attempt[key] = value
                identity = {"testResult": attempt}
                events[1]["children"].append(identity)
                events.insert(
                    2,
                    {
                        "id": identity,
                        "testResult": {"status": "PASSED", "cachedLocally": True},
                    },
                )
                report = "\n".join(map(json.dumps, events))
                self.assertEqual(self.run_fake(report).status, "indeterminate")

    def test_attempt_cache_metadata(self) -> None:
        local = {"cachedLocally": True}
        remote = {"executionInfo": {"cachedRemotely": True}}
        for flags, cached, expected in (
            (local, 1, "cached"),
            (remote, 1, "cached"),
            ({**local, **remote}, 1, "cached"),
            (local, 0, "indeterminate"),
            (remote, 0, "indeterminate"),
            ({}, 1, "indeterminate"),
            ({"cachedLocally": 0}, 0, "indeterminate"),
            ({"executionInfo": None}, 0, "indeterminate"),
            ({"executionInfo": {"cachedRemotely": "false"}}, 0, "indeterminate"),
        ):
            with self.subTest(flags=flags, cached=cached):
                events = [
                    json.loads(line) for line in _report(cached=cached).splitlines()
                ]
                target = events[2]["id"]["testSummary"]
                identity = {
                    "testResult": {**target, "run": 1, "shard": 1, "attempt": 1}
                }
                events[1]["children"].append(identity)
                events.insert(
                    2, {"id": identity, "testResult": {"status": "PASSED", **flags}}
                )
                result = self.run_fake("\n".join(map(json.dumps, events)))
                self.assertEqual(result.status, expected)
                self.assertEqual(
                    result.attempt_cache_hits, 1 if expected == "cached" else None
                )

    def test_attempts_must_support_passing_summary(self) -> None:
        for status, runs, expected in (
            ("PASSED", 1, "passed"),
            ("PASSED", 2, "indeterminate"),
            ("FAILED", 1, "indeterminate"),
            ("SKIPPED", 1, "indeterminate"),
            ("NO_STATUS", 1, "indeterminate"),
        ):
            with self.subTest(status=status, runs=runs):
                events = [json.loads(line) for line in _report(runs=runs).splitlines()]
                target = events[2]["id"]["testSummary"]
                identity = {
                    "testResult": {**target, "run": 1, "shard": 1, "attempt": 1}
                }
                events[1]["children"].append(identity)
                events.insert(2, {"id": identity, "testResult": {"status": status}})
                report = "\n".join(map(json.dumps, events))
                self.assertEqual(self.run_fake(report).status, expected)

    def test_stream_structure(self) -> None:
        start, completed, summary, finish, logs = _report().splitlines(keepends=True)
        other = _report(configuration="other").splitlines(keepends=True)[2]
        mixed = json.loads(completed)
        mixed["children"][0] = json.loads(other)["id"]
        for report in (
            completed + summary + finish + logs,
            start + completed + summary + logs,
            start + completed + summary + finish,
            start + completed + finish + logs,
            start + summary + finish + logs,
            start + summary + completed + finish + logs,
            start + completed + finish + summary + logs,
            start + completed + summary + summary + finish + logs,
            start + completed + summary + finish + finish + logs,
            start + completed + other + finish + logs,
            start + json.dumps(mixed) + "\n" + other + finish + logs,
        ):
            with self.subTest(report=report):
                self.assertEqual(self.run_fake(report).status, "indeterminate")

    def test_invalid_selection_before_tool_lookup(self) -> None:
        with self.assertRaisesRegex(ValueError, "target"):
            test(Project(self.root), "--test_arg=unsafe")

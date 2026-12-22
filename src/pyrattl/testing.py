"""Run a declared Rattle test and interpret its Bazel Build Event Protocol report."""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from ._bep import _object, decode_event
from .project import CommandResult, Project, validate_target

__all__ = ["TestResult", "test"]

_Status = Literal[
    "passed",
    "cached",
    "failed",
    "timeout",
    "flaky",
    "build_failed",
    "missing",
    "indeterminate",
]


@dataclass(frozen=True)
class TestResult:
    """Outcome for one label, with the original command and Bazel status."""

    __test__ = False
    target: str
    status: _Status
    command: CommandResult
    overall_status: str | None = None
    total_runs: int = 0
    cached_runs: int = 0


def _count(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("Invalid BEP count")
    return value


def _summary(path: Path, target: str) -> dict[str, object] | None:
    summary = None
    target_status = None
    finished = False
    with path.open(encoding="utf-8") as events:
        for line in events:
            if finished:
                raise ValueError("Events after last message")
            event = decode_event(line)
            finished = event.get("lastMessage") is True
            event_id = _object(event.get("id"))
            if len(event_id) != 1:
                raise ValueError("Expected one Bazel event identity")
            if "targetSummary" in event_id:
                if _object(event_id["targetSummary"]).get("label") == target:
                    if target_status is not None:
                        raise ValueError("Ambiguous target summaries")
                    payload = _object(event.get("targetSummary"))
                    target_status = payload.get("overallTestStatus")
                continue
            if "testSummary" not in event_id:
                continue
            if _object(event_id["testSummary"]).get("label") != target:
                continue
            if summary is not None:
                raise ValueError("Ambiguous test summaries")
            summary = _object(event.get("testSummary"))
    # Bazel may emit only a TargetSummary when a test fails to build.
    if summary is None and target_status == "FAILED_TO_BUILD":
        summary = {"overallStatus": target_status}
    if (
        summary is not None
        and target_status is not None
        and target_status != summary.get("overallStatus")
    ):
        raise ValueError("Conflicting target and test summaries")
    if summary is not None and not finished:
        raise ValueError("Incomplete event stream")
    return summary


def _result(path: Path, target: str, command: CommandResult) -> TestResult:
    try:
        summary = _summary(path, target)
        if summary is None:
            return TestResult(target, "missing", command)
        overall = summary.get("overallStatus")
        if not isinstance(overall, str):
            raise TypeError("Missing Bazel status")
        runs = _count(summary.get("totalRunCount", 0))
        cached = _count(summary.get("totalNumCached", 0))
        if cached > runs:
            raise ValueError("Invalid cached count")
    except FileNotFoundError:
        return TestResult(target, "missing", command)
    except (OSError, TypeError, ValueError, RecursionError):
        return TestResult(target, "indeterminate", command)

    status: _Status = "indeterminate"
    if overall == "PASSED" and runs and command.returncode == 0:
        status = "cached" if cached else "passed"
    elif overall == "FAILED":
        status = "failed"
    elif overall == "TIMEOUT":
        status = "timeout"
    elif overall == "FLAKY":
        status = "flaky"
    elif overall == "FAILED_TO_BUILD":
        status = "build_failed"
    return TestResult(target, status, command, overall, runs, cached)


def test(project: Project, target: str) -> TestResult:
    """Run one explicit test label. No test outcome establishes a proof verdict."""
    target = validate_target(target)
    with TemporaryDirectory(prefix="pyrattl-test-") as directory:
        path = Path(directory).absolute() / "events.json"
        command = project.invoke(
            "bazel", "test", f"--build_event_json_file={path}", "--", target
        )
        return _result(path, target, command)


# Prevent pytest from collecting this function when imported by a test module.
vars(test)["__test__"] = False

"""Run a declared Rattle test and interpret its Bazel Build Event Protocol report."""

import stat
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from ._bep import _Object, _object, _records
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
    invocation: str = ""
    events: bytes = b""
    configuration: str | None = None
    attempt_cache_hits: int | None = None


def _count(value: object) -> int:
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("Invalid BEP count")
    return value


def _cached_attempt(data: _Object) -> bool:
    # Protobuf JSON omits false booleans. Both flags describe the same attempt.
    local = data.get("cachedLocally", False)
    remote = _object(data.get("executionInfo", {})).get("cachedRemotely", False)
    if not isinstance(local, bool) or not isinstance(remote, bool):
        raise TypeError("Invalid test cache metadata")
    return local or remote


def _summary(result: TestResult) -> tuple[str, _Object, int | None] | None:
    configuration = None
    completed = finished = False
    summary = None
    target_status = None
    attempts: list[object] = []
    cache_hits = 0
    for kind, identity, field, data in _records(result.events):
        if kind == "started":
            if (
                field != "started"
                or data.get("uuid") != result.invocation
                or data.get("command") != "test"
            ):
                raise ValueError("Unexpected Bazel invocation")
        elif kind == "buildFinished":
            exit_code = _object(data.get("exitCode"))
            code = _count(exit_code.get("code", 0))
            names = {0: "SUCCESS", 1: "BUILD_FAILURE", 3: "TESTS_FAILED"}
            if (
                identity
                or field != "finished"
                or data.get("overallSuccess", code == 0) is not (code == 0)
                or (code == 0 and "failureDetail" in data)
                or code != result.command.returncode
                or code not in names
                or exit_code.get("name") != names[code]
            ):
                raise ValueError("Unexpected Bazel finish")
            finished = True
        elif kind in ("targetCompleted", "testResult", "testSummary", "targetSummary"):
            if identity.get("label") != result.target:
                continue
            if kind == "targetCompleted":
                aspect = identity.get("aspect", "")
                if not isinstance(aspect, str):
                    raise TypeError("Invalid target aspect")
                if aspect:
                    continue
            elif "aspect" in identity:
                raise ValueError("Unexpected summary aspect")
            config = _object(identity.get("configuration")).get("id")
            if (
                finished
                or not isinstance(config, str)
                or not config.strip()
                or config == "none"
                or (configuration is not None and configuration != config)
            ):
                raise ValueError("Unexpected configured target")
            if kind == "targetCompleted":
                if configuration is not None or field != "completed":
                    raise ValueError("Invalid target completion")
                configuration = config
                success = data.get("success", False)
                if not isinstance(success, bool):
                    raise TypeError("Invalid completion status")
                if success and "failureDetail" in data:
                    raise ValueError("Conflicting target completion")
                completed = success
            elif configuration is None or field != kind or target_status is not None:
                raise ValueError("Unexpected Bazel summary")
            elif kind == "testResult":
                if summary is not None:
                    raise ValueError("Test attempt after summary")
                for key in ("run", "shard", "attempt"):
                    if not _count(identity.get(key)):
                        raise ValueError("Invalid test attempt identity")
                attempts.append(data.get("status"))
                cache_hits += _cached_attempt(data)
            elif kind == "testSummary":
                if summary is not None:
                    raise ValueError("Ambiguous test summary")
                summary = data
            else:
                target_status = data.get("overallTestStatus")
                built = data.get("overallBuildSuccess", False)
                if (
                    not isinstance(target_status, str)
                    or not isinstance(built, bool)
                    or (built and not completed)
                    or (not built and target_status != "FAILED_TO_BUILD")
                ):
                    raise ValueError("Invalid target summary")
        elif field in (
            "started",
            "finished",
            "completed",
            "testResult",
            "testSummary",
            "targetSummary",
        ):
            raise ValueError("Mismatched Bazel payload")

    if not finished:
        raise ValueError("Missing Bazel finish")
    if summary is None and target_status == "FAILED_TO_BUILD":
        summary = {"overallStatus": target_status}
    if summary is None or configuration is None:
        return None
    overall = summary.get("overallStatus")
    if (target_status is not None and target_status != overall) or (
        not completed and overall != "FAILED_TO_BUILD"
    ):
        raise ValueError("Conflicting target and test summaries")
    if attempts and (
        len(attempts) != summary.get("totalRunCount")
        or (overall == "PASSED" and any(status != "PASSED" for status in attempts))
        or (overall in ("FAILED", "TIMEOUT") and overall not in attempts)
    ):
        raise ValueError("Test attempts contradict summary")
    return configuration, summary, cache_hits if attempts else None


def _result(result: TestResult) -> TestResult:
    try:
        evidence = _summary(result)
        if evidence is None:
            return replace(result, status="missing")
        configuration, summary, cache_hits = evidence
        overall = summary.get("overallStatus")
        if not isinstance(overall, str):
            raise TypeError("Missing Bazel status")
        runs = _count(summary.get("totalRunCount", 0))
        cached = _count(summary.get("totalNumCached", 0))
        if overall == "PASSED" and summary.get("failed", []) != []:
            raise ValueError("Passing summary includes failed runs")
        if cached > runs or (cache_hits is not None and cache_hits != cached):
            raise ValueError("Invalid cached count")
    except (TypeError, ValueError, RecursionError):
        return result

    status: _Status = "indeterminate"
    code = result.command.returncode
    if overall == "PASSED" and runs and code == 0:
        status = "cached" if cached else "passed"
    elif overall == "FAILED" and runs and code == 3:
        status = "failed"
    elif overall == "TIMEOUT" and runs and code == 3:
        status = "timeout"
    elif overall == "FLAKY" and runs and code == 0:
        status = "flaky"
    elif overall == "FAILED_TO_BUILD" and code == 1:
        status = "build_failed"
    return replace(
        result,
        status=status,
        overall_status=overall,
        total_runs=runs,
        cached_runs=cached,
        configuration=configuration,
        attempt_cache_hits=cache_hits,
    )


def test(project: Project, target: str) -> TestResult:
    """Run one explicit test label. No test outcome establishes a proof verdict."""
    target = validate_target(target)
    invocation = str(uuid4())
    with TemporaryDirectory(prefix="pyrattl-test-") as directory:
        path = Path(directory).absolute() / "events.json"
        command = project.invoke(
            "bazel",
            "test",
            f"--invocation_id={invocation}",
            f"--build_event_json_file={path}",
            "--",
            target,
        )
        result = TestResult(target, "indeterminate", command, invocation=invocation)
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                return result
            events = path.read_bytes()
        except FileNotFoundError:
            return replace(result, status="missing")
        except OSError:
            return result
        if not events:
            return replace(result, status="missing")
        return _result(replace(result, events=events))


# Prevent pytest from collecting this function when imported by a test module.
vars(test)["__test__"] = False

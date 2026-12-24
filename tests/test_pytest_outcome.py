import unittest
from pathlib import Path
from typing import cast

from pyrattl.project import CommandResult
from pyrattl.pytest_outcome import Outcome, classify_test
from pyrattl.testing import TestResult, _Status


def result(
    status: str,
    *,
    runs: int = 1,
    cached: int = 0,
    code: int = 0,
    overall: str | None = None,
    attempt_cache_hits: int | None = None,
) -> TestResult:
    command = CommandResult(("bazel", "test", "//:check"), Path("."), code, b"", b"")
    statuses = {
        "passed": "PASSED",
        "cached": "PASSED",
        "failed": "FAILED",
        "timeout": "TIMEOUT",
        "flaky": "FLAKY",
        "build_failed": "FAILED_TO_BUILD",
    }
    return TestResult(
        "//:check",
        cast(_Status, status),
        command,
        overall_status=overall if overall is not None else statuses.get(status),
        total_runs=runs,
        cached_runs=cached,
        attempt_cache_hits=attempt_cache_hits,
    )


class OutcomeTests(unittest.TestCase):
    def test_passed_and_cached_results(self) -> None:
        self.assertEqual(classify_test(result("passed")), Outcome(True, "passed", 1, 0))
        self.assertEqual(
            classify_test(result("cached", runs=3, cached=2)),
            Outcome(True, "cached", 3, 2),
        )
        self.assertEqual(
            classify_test(result("cached", runs=3, cached=2), require_uncached=True),
            Outcome(False, "cached", 3, 2),
        )

    def test_flaky_result_and_other_ambiguous_results_fail_closed(self) -> None:
        for status, reason in (
            ("unknown", "unknown"),
            ("missing", "missing"),
            ("flaky", "flaky"),
            ("indeterminate", "inconsistent"),
        ):
            with self.subTest(status=status):
                self.assertEqual(
                    classify_test(result(status)), Outcome(False, reason, 1, 0)
                )

    def test_failure_statuses_fail(self) -> None:
        for status, code in (("failed", 3), ("timeout", 3), ("build_failed", 1)):
            with self.subTest(status=status):
                self.assertEqual(
                    classify_test(result(status, code=code)),
                    Outcome(False, status, 1, 0),
                )

    def test_build_failure_without_test_runs_is_preserved(self) -> None:
        self.assertEqual(
            classify_test(result("build_failed", runs=0, code=1)),
            Outcome(False, "build_failed", 0, 0),
        )

    def test_contradictory_public_evidence_fails_closed(self) -> None:
        cases = (
            result("passed", code=3),
            result("failed", code=0),
            result("passed", overall="FAILED"),
            result("cached", cached=1, attempt_cache_hits=0),
            result("passed", attempt_cache_hits=1),
        )
        for candidate in cases:
            with self.subTest(candidate=candidate):
                self.assertEqual(
                    classify_test(candidate),
                    Outcome(
                        False,
                        "inconsistent",
                        candidate.total_runs,
                        candidate.cached_runs,
                    ),
                )

    def test_contradictory_counts_fail_closed(self) -> None:
        self.assertEqual(
            classify_test(result("passed", runs=2, cached=1)),
            Outcome(False, "inconsistent", 2, 1),
        )
        self.assertEqual(
            classify_test(result("cached", runs=0, cached=0)),
            Outcome(False, "inconsistent", 0, 0),
        )
        self.assertEqual(
            classify_test(result("passed", runs=1, cached=2)),
            Outcome(False, "inconsistent", 0, 0),
        )

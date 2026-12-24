import unittest

from pyrattl.project import CommandResult
from pyrattl.pytest_outcome import Outcome, classify_test
from pyrattl.testing import TestResult


def result(status: str, *, runs: int = 1, cached: int = 0) -> TestResult:
    command = CommandResult(("bazel", "test", "//:check"), ".", 0, b"", b"")
    return TestResult("//:check", status, command, total_runs=runs, cached_runs=cached)  # type: ignore[arg-type]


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

    def test_unknown_missing_flaky_and_inconsistent_fail_closed(self) -> None:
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
        for status in ("failed", "timeout", "build_failed"):
            with self.subTest(status=status):
                self.assertEqual(
                    classify_test(result(status)), Outcome(False, status, 1, 0)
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

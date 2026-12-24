"""Apply the pytest policy to a :class:`~pyrattl.testing.TestResult`."""

from dataclasses import dataclass
from typing import Final

from .testing import TestResult

__all__ = ["Outcome", "classify_test"]


@dataclass(frozen=True)
class Outcome:
    """The result of deciding whether a Rattle test may pass pytest."""

    pass_test: bool
    reason: str
    runs: int
    cached: int


_KNOWN_STATUSES: Final = frozenset(
    {"passed", "cached", "failed", "timeout", "build_failed"}
)


def _counts(result: TestResult) -> tuple[int, int] | None:
    """Return usable run counts, or ``None`` for contradictory evidence."""

    runs = result.total_runs
    cached = result.cached_runs
    if (
        type(runs) is not int
        or type(cached) is not int
        or runs < 0
        or cached < 0
        or cached > runs
    ):
        return None
    return runs, cached


def _evidence_is_consistent(
    result: TestResult, status: str, runs: int, cached: int
) -> bool:
    """Check the public fields that describe a classified Bazel outcome."""

    attempt_cache_hits = result.attempt_cache_hits
    if attempt_cache_hits is not None and (
        type(attempt_cache_hits) is not int
        or attempt_cache_hits < 0
        or attempt_cache_hits != cached
    ):
        return False

    expected: dict[str, tuple[int, str]] = {
        "passed": (0, "PASSED"),
        "cached": (0, "PASSED"),
        "failed": (3, "FAILED"),
        "timeout": (3, "TIMEOUT"),
        "flaky": (0, "FLAKY"),
        "build_failed": (1, "FAILED_TO_BUILD"),
    }
    if status not in expected:
        return True
    code, overall = expected[status]
    return (
        type(result.command.returncode) is int
        and result.command.returncode == code
        and result.overall_status == overall
    )


def classify_test(result: TestResult, require_uncached: bool = False) -> Outcome:
    """Classify a test result using a fail-closed pytest policy.

    Only a confirmed passing result, or a cached result when ``require_uncached``
    is false, is allowed to pass. Unsupported, absent, flaky, and contradictory
    results always fail. Counts are retained in every outcome for reporting.
    """

    if type(require_uncached) is not bool:
        raise TypeError("require_uncached must be a bool")

    counts = _counts(result)
    if counts is None:
        return Outcome(False, "inconsistent", 0, 0)
    runs, cached = counts
    status = result.status

    if not _evidence_is_consistent(result, status, runs, cached):
        return Outcome(False, "inconsistent", runs, cached)

    if status == "passed":
        if runs <= 0 or cached != 0:
            return Outcome(False, "inconsistent", runs, cached)
        return Outcome(True, "passed", runs, cached)
    if status == "cached":
        if runs <= 0 or cached <= 0:
            return Outcome(False, "inconsistent", runs, cached)
        return Outcome(not require_uncached, "cached", runs, cached)
    if status in {"failed", "timeout"}:
        if runs <= 0:
            return Outcome(False, "inconsistent", runs, cached)
        return Outcome(False, status, runs, cached)
    if status == "build_failed":
        return Outcome(False, status, runs, cached)
    if status == "flaky":
        return Outcome(False, "flaky", runs, cached)
    if status == "missing":
        return Outcome(False, "missing", runs, cached)
    if status == "indeterminate":
        return Outcome(False, "inconsistent", runs, cached)
    if status not in _KNOWN_STATUSES:
        return Outcome(False, "unknown", runs, cached)
    return Outcome(False, "inconsistent", runs, cached)

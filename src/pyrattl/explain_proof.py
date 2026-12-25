"""Explain a recorded proof verdict without inferring one from build success."""

from .explain_catalog import Hint, hint
from .proof import ProofReport

__all__ = ["verdict_hint"]

_UNRESOLVED = hint("proof.unresolved")
_ANCHOR = _UNRESOLVED.doc_anchor
_REVIEW = Hint(
    "proof.review",
    "The reported verdict, build outcome or proof modes need review.",
    "Reconcile the requested and actual modes with the original build events "
    "before relying on this verdict.",
    _ANCHOR,
)
_FAILED = Hint(
    "proof.failed",
    "The target failed to build. This alone does not identify a rejected proof.",
    "Inspect the target diagnostics to distinguish a compiler error from a rejected proof.",
    _ANCHOR,
)
_VERIFIED = Hint(
    "proof.verified",
    "The report records a verified verdict.",
    "Check the independent verdict's scope and assumptions for this invocation.",
    _ANCHOR,
)
_INCOMPLETE = Hint(
    "proof.incomplete",
    "The command exited unsuccessfully without a conclusive proof verdict.",
    "Check the invocation's build events for an interruption or missing completion.",
    _ANCHOR,
)
_UNKNOWN_MODE = Hint(
    "proof.mode_unknown",
    "The actual build mode is unknown. Build success alone cannot establish proof.",
    "Check the configured target's independent build metadata for its actual mode.",
    _ANCHOR,
)


def verdict_hint(report: ProofReport) -> Hint:
    """Explain the supplied verdict, flagging conflicts without changing it."""
    actual = report.actual_mode
    requested = report.requested_mode
    code = report.command.returncode
    if actual is not None and actual != requested:
        return _REVIEW
    if any(
        d.startswith(
            (
                "Proof event mismatch:",
                "Independent proof chain unavailable:",
                "Proof chain requires",
                "Proof chain lookup unavailable:",
            )
        )
        for d in report.diagnostics
    ):
        return _REVIEW

    if report.verdict == "failed":
        return _FAILED if code == 1 else _REVIEW
    if report.verdict == "skipped":
        return (
            hint("proof.skipped") if requested == "unproved" and not code else _REVIEW
        )
    if report.verdict == "verified":
        if (
            actual != "proved"
            or code
            or "No independent proof verdict available" in report.diagnostics
        ):
            return _REVIEW
        return _VERIFIED
    if code:
        return _INCOMPLETE
    return _UNKNOWN_MODE if actual is None else _UNRESOLVED

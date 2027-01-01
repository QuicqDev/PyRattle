"""Explain assumption provenance using only safe categories from a proof report."""

from .explain_catalog import Hint, hint
from .proof import ProofReport

__all__ = ["binding_hints"]

_ANCHOR = "docs/proof.md#record-provenance-and-inspect-assumptions"
_UNBOUND = Hint(
    "evidence.unbound",
    "There is insufficient evidence to bind assumptions to this build.",
    "Check the independent lookup for this target and invocation, including input, "
    "configuration and executable digests.",
    _ANCHOR,
)
_OUTPUTS = Hint(
    "evidence.outputs",
    "The default outputs need review.",
    "Check the configured output root and the exact executable and sidecar membership.",
    _ANCHOR,
)
_UNREADABLE = Hint(
    "evidence.unreadable",
    "The assumptions sidecar could not be read.",
    "Check that the declared sidecar is a readable regular file containing UTF-8.",
    _ANCHOR,
)
_CONDITIONAL = Hint(
    "evidence.conditional_mir",
    "Fresh evidence describes a conditional MIR contract and gives no guarantee "
    "about the native executable.",
    "Review every assumed foreign contract privately before relying on the MIR result.",
    _ANCHOR,
)
_UNINSPECTED = Hint(
    "evidence.uninspected",
    "The published assumptions sidecar was not inspected.",
    "Supply independent binary output metadata and review the assumptions.",
    _ANCHOR,
)
_UNKNOWN_SCOPE = Hint(
    "evidence.unknown_scope",
    "The inspected assumptions sidecar has unknown scope.",
    "Review the full text and its format. An empty or unfamiliar list cannot rule out assumptions.",
    _ANCHOR,
)
_UNPUBLISHED = Hint(
    "evidence.unpublished",
    "The producer lists an assumptions sidecar missing from publication.",
    "Reconcile the producer and publication outputs before relying on this build.",
    _ANCHOR,
)
_REVIEW = Hint(
    "evidence.review",
    "The evidence needs a provenance review.",
    "Compare the recorded outputs with independent build metadata before retrying.",
    _ANCHOR,
)

# Match whole diagnostics only. In particular, never parse paths or exception text.
_DIAGNOSTICS = {
    "Inspected assumptions sidecar has unknown scope": _UNKNOWN_SCOPE,
    "Independent proof chain unavailable: Producer assumptions sidecar was not published": _UNPUBLISHED,
    "Published assumptions sidecar was not inspected": _UNINSPECTED,
    "Reviewed guarantee differs from conditional MIR evidence": _CONDITIONAL,
    "Assumption evidence is missing": hint("evidence.missing"),
    "Assumption evidence is unreadable": _UNREADABLE,
    "Expected one target-named output": _OUTPUTS,
    "Ambiguous default outputs": _OUTPUTS,
    "Expected an executable in the configured Bazel output tree": _OUTPUTS,
}
# These are already covered by freshness or concern the verdict alone.
_CONTEXT = {
    "Proof chain independently corroborated",
    "Assumption evidence is stale",
    "Assumption evidence is unbound",
    "No independent proof verdict available",
    "Actual build mode unavailable",
    "Actual build mode differs from requested mode",
    "Unproved build observed without opt-in",
    "Proofs skipped",
}


def binding_hints(report: ProofReport) -> tuple[Hint, ...]:
    """Return the binding status first, then distinct checks in diagnostic order."""
    checks: list[Hint] = []
    if report.freshness == "stale":
        checks.append(hint("evidence.stale"))
    elif report.freshness == "unbound":
        checks.append(_UNBOUND)
    elif report.scope == "conditional-mir":
        checks.append(_CONDITIONAL)
    elif report.scope == "unknown":
        checks.append(_UNKNOWN_SCOPE)
    elif report.scope != "main-mir" or report.verdict != "verified":
        checks.append(_REVIEW)

    # A conditional guarantee alone still needs an assumptions review.
    needs_review = report.scope == "conditional-mir" and report.freshness != "fresh"
    for diagnostic in report.diagnostics:
        if report.freshness == "fresh" and diagnostic in {
            "Assumption evidence is stale",
            "Assumption evidence is unbound",
            "Assumption evidence is missing",
            "Assumption evidence is unreadable",
        }:
            needs_review = True
            continue
        if diagnostic not in _CONTEXT:
            check = _DIAGNOSTICS.get(diagnostic, _REVIEW)
            if check not in checks:
                checks.append(check)
    if needs_review and _REVIEW not in checks:
        checks.append(_REVIEW)
    return tuple(checks)

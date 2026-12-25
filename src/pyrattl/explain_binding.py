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
_REVIEW = Hint(
    "evidence.review",
    "The evidence needs a provenance review.",
    "Compare the recorded outputs with independent build metadata before retrying.",
    _ANCHOR,
)

# Match whole diagnostics only. In particular, never parse paths or exception text.
_DIAGNOSTICS = {
    "Assumption evidence is missing": hint("evidence.missing"),
    "Assumption evidence is unreadable": _UNREADABLE,
    "Expected one target-named output": _OUTPUTS,
    "Ambiguous default outputs": _OUTPUTS,
    "Expected an executable in the configured Bazel output tree": _OUTPUTS,
}
# These are already covered by freshness or concern the verdict alone.
_CONTEXT = {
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
    if report.freshness == "stale":
        primary = hint("evidence.stale")
    elif report.freshness == "unbound":
        primary = _UNBOUND
    elif report.scope == "conditional-mir":
        primary = _CONDITIONAL
    else:
        primary = _REVIEW

    checks = [primary]
    contradictory = (
        report.scope == "conditional-mir" and report.freshness != "fresh"
    ) or (report.freshness == "unbound" and report.scope == "conditional-mir")
    for diagnostic in report.diagnostics:
        if report.freshness == "fresh" and diagnostic in {
            "Assumption evidence is stale",
            "Assumption evidence is unbound",
            "Assumption evidence is missing",
            "Assumption evidence is unreadable",
        }:
            contradictory = True
            continue
        if diagnostic not in _CONTEXT:
            check = _DIAGNOSTICS.get(diagnostic, _REVIEW)
            if check not in checks:
                checks.append(check)
    if contradictory and _REVIEW not in checks:
        checks.append(_REVIEW)
    return tuple(checks)

"""Stable, local next-step hints for project diagnostics.

The catalog deliberately contains plain text only.  Callers can persist the
``id`` and resolve it again after an upgrade without carrying compiler output,
paths, or other potentially sensitive data along with the hint.
"""

from dataclasses import dataclass

__all__ = ["Hint", "hint"]


@dataclass(frozen=True, slots=True)
class Hint:
    """A stable explanation and one bounded next step."""

    id: str
    summary: str
    next_step: str
    doc_anchor: str


_UNKNOWN_SUMMARY = "No specific guidance is available for this result."
_UNKNOWN_NEXT_STEP = "Review the recorded diagnostics and verify the relevant evidence before retrying."
_UNKNOWN_ANCHOR = "docs/project.md#running-trusted-tools-in-a-workspace"


_CATALOG: dict[str, Hint] = {
    "compiler.syntax": Hint(
        "compiler.syntax",
        "The source contains a compiler-reported syntax error.",
        "Edit the reported source location, then compile the same source again.",
        "docs/compiler_diagnostics.md#reading-rattle-compiler-stderr",
    ),
    "compiler.invocation": Hint(
        "compiler.invocation",
        "The compiler invocation did not accept the requested inputs.",
        "Check the source list and compiler options, then repeat the invocation.",
        "docs/compiler_diagnostics.md#reading-rattle-compiler-stderr",
    ),
    "compiler.unknown": Hint(
        "compiler.unknown",
        "The compiler result needs review before a cause can be assigned.",
        "Inspect the structured diagnostic and preserve its original record for review.",
        "docs/compiler_diagnostics.md#reading-rattle-compiler-stderr",
    ),
    "build.failure": Hint(
        "build.failure",
        "The build did not produce a trusted binary.",
        "Review the build diagnostics and correct the failing target or tool input.",
        "docs/build.md#build-a-trusted-rattle-binary",
    ),
    "build.no_events": Hint(
        "build.no_events",
        "The build ended without the evidence needed to explain its result.",
        "Check the build command and retain its diagnostics before trying again.",
        "docs/build.md#when-a-program-is-available",
    ),
    "proof.unresolved": Hint(
        "proof.unresolved",
        "A successful build does not establish a verified proof.",
        "Inspect the proof verdict and its evidence before treating the result as verified.",
        "docs/proof.md#interpret-the-verdict",
    ),
    "proof.skipped": Hint(
        "proof.skipped",
        "Proof was skipped, so the build result remains unverified.",
        "Run the requested proof explicitly and record its resulting evidence.",
        "docs/proof.md#interpret-the-verdict",
    ),
    "evidence.missing": Hint(
        "evidence.missing",
        "Required evidence is missing from the result.",
        "Locate the missing evidence record and rerun the producing step.",
        "docs/proof.md#record-provenance-and-inspect-assumptions",
    ),
    "evidence.stale": Hint(
        "evidence.stale",
        "The available evidence is no longer current for this result.",
        "Refresh the evidence from the current build before reviewing the verdict.",
        "docs/assumptions.md#inspect-a-binarys-assumptions",
    ),
    "signal.review": Hint(
        "signal.review",
        "The process ended by signal and its cause needs review.",
        "Check the signal guidance and inspect stderr privately for supporting evidence.",
        "docs/diagnostics.md#what-to-check",
    ),
}


def hint(identifier: str) -> Hint:
    """Return the immutable hint for *identifier*.

    Unknown identifiers retain their identity for correlation, while the
    guidance remains fixed and does not echo untrusted input.  The fallback is
    intentionally short and bounded so it is safe for reports and summaries.
    """

    if not isinstance(identifier, str):
        identifier = "unknown"
    return _CATALOG.get(
        identifier,
        Hint(identifier, _UNKNOWN_SUMMARY, _UNKNOWN_NEXT_STEP, _UNKNOWN_ANCHOR),
    )

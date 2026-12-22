"""Request a target's default proof checks through Bazel."""

from .build import build
from .project import Project
from .proof import ProofReport, proof_report


def verify(project: Project, target: str) -> ProofReport:
    """Build one target and assess the proof evidence from that invocation."""
    result = build(project, target)
    return proof_report(
        command=result.command,
        target=result.target,
        invocation=result.invocation,
        outputs=result.outputs,
        events=result.events,
        build_diagnostics=result.diagnostics,
    )

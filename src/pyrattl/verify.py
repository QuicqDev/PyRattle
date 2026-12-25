"""Request a target's default proof checks through Bazel."""

from .project import Project
from .proof import (
    Mode,
    ProofCorroboration,
    ProofProvenance,
    ProofReport,
    _validate_modes,
    proof_report,
)


def verify(
    project: Project,
    target: str,
    *,
    provenance: ProofProvenance | None = None,
    corroboration: ProofCorroboration | None = None,
    requested_mode: Mode = "proved",
    allow_unproved: bool = False,
) -> ProofReport:
    """Build the configured target. Mode declarations never change Bazel flags."""
    actual_mode = provenance.actual_mode if provenance else None
    _validate_modes(requested_mode, actual_mode, allow_unproved)
    if actual_mode == "unproved" and allow_unproved is not True:
        raise ValueError("Configured unproved builds require allow_unproved=True")

    result = project.build(target)
    diagnostics = result.diagnostics
    record = None
    if (
        provenance is not None
        and result.executable is not None
        and not result.command.returncode
        and not result.diagnostics
        and actual_mode != "unproved"
        and requested_mode == "proved"
    ):
        try:
            record = provenance.lookup(result.target, result.invocation)
        except OSError as error:
            diagnostics += (f"Proof metadata unavailable: {error}",)
    return proof_report(
        command=result.command,
        target=result.target,
        invocation=result.invocation,
        outputs=result.outputs,
        events=result.events,
        build_diagnostics=diagnostics,
        requested_mode=requested_mode,
        allow_unproved=allow_unproved,
        actual_mode=actual_mode,
        upstream_revision=provenance.upstream_revision if provenance else None,
        tool_versions=provenance.tool_versions if provenance else (),
        inputs_digest=provenance.inputs_digest if provenance else None,
        configuration_digest=provenance.configuration_digest if provenance else None,
        bin_root=provenance.bin_root if provenance else None,
        binary_outputs=record,
        corroboration=corroboration,
    )

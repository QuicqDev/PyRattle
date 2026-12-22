# Inspect proof evidence for a build

Run `project.check("//pkg:app")` for a normal Bazel build. The report retains
the invocation ID, raw event stream, command and diagnostics. If your build
system independently records configured outputs, supply a `ProofProvenance`
to bind the assumptions file during that same check.

The following example takes an application-owned index of trusted records
that the build system updates during the build. The index must distinguish
workspaces and return a unique record for this target and invocation, even
on cache hits. Return `None` for unavailable or ambiguous records. An
`OSError` during lookup leaves the evidence unbound and adds a diagnostic.

```python
from collections.abc import Mapping
from pathlib import Path

from pyrattl import Project
from pyrattl.proof import BinaryOutputs, ProofProvenance, ProofReport


def inspect_build(
    project: Project,
    bin_root: Path,
    inputs_digest: str,
    configuration_digest: str,
    records: Mapping[tuple[str, str], BinaryOutputs],
) -> ProofReport:
    provenance = ProofProvenance(
        bin_root=bin_root,
        inputs_digest=inputs_digest,
        configuration_digest=configuration_digest,
        lookup=lambda target, invocation: records.get((target, invocation)),
    )
    report = project.check("//pkg:app", provenance=provenance)
    print(report.verdict, report.freshness, report.evidence_source, report.scope)
    if report.assumptions is not None:
        print(report.assumptions, end="")
    return report
```

Import `Build` and `BinaryOutputs` from `pyrattl.proof`. The index must supply
a `Build(target, invocation, bin_root, inputs_digest, configuration_digest)`
from the recorded action and a `BinaryOutputs(build, executable, sidecar,
sidecar_sha256, executable_sha256)` with absolute paths and SHA-256 hex
digests. Set both sidecar fields to `None` if the action published no list.
Keep these records independent of the expected configuration and the local
files. Copying the lookup arguments into an old record defeats replay
detection. PyRattle supplies no live index for the pinned toolchain.

The lookup runs only for a successful proof request with supported default
outputs. PyRattle checks the event stream and compares the published files
with the record. A rejected output group leaves evidence unbound. Inspect
`report.diagnostics` for errors such as a listed file missing on disk.
Timestamps have no bearing on freshness.

## Interpret the verdict

At [the pinned Rattle revision][rules], both
proved and unproved binaries can be published successfully. PyRattle
has no independently supported proof verdict to consume, so `verified` is
reserved. Even an exit code of zero with `actual_mode="proved"` yields
`indeterminate`. Preserve `report.command.stdout` and `report.command.stderr`
for the original bytes. A `failed` verdict means the command failed and
does not identify a failed theorem.

On `Project.check` and `verify`, an explicit unproved request or a known
`provenance.actual_mode="unproved"` requires `allow_unproved=True` before
launch. The mode arguments describe a configured target. They do not
change its Bazel flags. Supply `upstream_revision`, `tool_versions` and
`actual_mode` on the provenance object when known. These are recorded
metadata and cannot establish a verdict.

For an already completed build, `proof_report` inspects supplied evidence
without launching a tool. Pass
`requested_mode="unproved", allow_unproved=True` to record that choice.
Omitting opt-in for that request raises `ValueError`. Report a known
configured mode separately with `actual_mode`. Leave it unset if unavailable.
A successful explicitly skipped build is `skipped` unless a known proved
mode contradicts the request. An observed unproved mode also yields
`skipped`, with a diagnostic if unauthorized. Reject that result even if
the command succeeded. A command failure takes precedence over skipping.

## Record provenance and inspect assumptions

Pass `upstream_revision`, `tool_versions` (a tuple of name and version
pairs), `inputs_digest` and `configuration_digest` when known. Missing values stay unavailable.
Use a unique invocation ID and supply the complete `outputs` tuple of
absolute default output paths from that invocation. Use stable, trusted
local files. For successful commands `artifact_digests` contains path and
SHA-256 hex pairs for readable regular files. These observations alone
cannot establish that a file belongs to this build.

For a binary with independently established output metadata, supply the
expected configured `bin_root`, the trusted `binary_outputs` record described
in [the assumptions guide](assumptions.md), and the independently known
`executable_sha256`. Obtain this metadata for the current inputs and
configuration again on cache hits. Never infer expected hashes from the
files being inspected. Omit the record if that binding is unavailable.

`freshness` describes only the assumptions file. A `fresh` result requires
nonempty input and configuration digests matching the independent
`binary_outputs.build` record, matching target, invocation, configured paths,
exact output membership and content digests for both files. `stale` indicates a mismatch and `unbound`
indicates insufficient evidence. Inspect `evidence.status` when `evidence`
is present. Read the entire `assumptions` text, including continuations.
An empty file can match its digest without establishing completeness.
The `conditional-mir` scope describes the foreign contract heading and
carries no guarantee about the native executable. Each foreign contract
is an assumption. A false contract can invalidate memory safety. The
backend, linker, libc and other native code remain trusted under the
[upstream threat model][trust]. Other scope is `unknown`. Missing evidence
and an empty list both leave the absence of assumptions unproven.

[trust]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#with-foreign-code

[rules]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L235-L252

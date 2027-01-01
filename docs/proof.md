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

If your index records the Bazel configuration ID, pass it as
`BinaryOutputs(..., bazel_configuration_id=...)`. This requires the matching
`targetCompleted.configuration.id` in the current build event stream.
Keep the independent configuration digest as well. The ID identifies a
configured target within Bazel and cannot attest to all proof inputs.
For offline reports with an event stream, use trusted local build events.
PyRattle checks the announced event graph, invocation, target and default
files again. Conflicting events or build diagnostics prevent binding.
Offline records without a Bazel ID can still be inspected without events.

## What the pinned build publishes

The [verdict action][action] runs `rattle verdict`. Its primary output
`NAME.verdict` is the executable. The [driver][driver] checks the program
in memory and writes the compiled bytes. [Publication][publish] copies
those bytes or the bytes of `NAME.unproved` to the same public path.

| Configured binary | Driver or action | Default files |
| --- | --- | --- |
| Ordinary proved | `check_program` | `NAME`, plus a logic list when declared |
| Foreign proved | `check_assuming` with `--image` | `NAME` and `NAME.verdict.axioms` |
| Unproved, including hosted | Build or link without a verdict | `NAME` |

The [foreign writer][hosted] emits the list before it writes the executable.
A list alone cannot establish completion. The [ordinary rule][rules] can
omit the list altogether. Neither the intermediate executable nor the
default files contain a separate verdict record. The default output group
does not identify which producer supplied the bytes to `RattlePublish`.

For a live verdict, a trusted build service would need to associate the
successful `RattleVerdict` result with the exact checked inputs, toolchain,
options and scope, then bind its output to the input of `RattlePublish`
and the published digests. On a cache hit it must identify the producer
of the reused result and bind that result to the current configured target
and invocation. A fresh log line may be absent. Account for trusted
[prechecked dependencies][checked] as well. The pinned rules do not publish
that chain in the default outputs. An output index alone can bind the
assumptions file but cannot establish proof success.

## Verification acceptance criteria

Accept a proof only if `report.verdict == "verified"` and
`report.scope` covers the property you need. Stop on `unknown`. Review
`report.diagnostics` and resolve any gaps or conflicts before acceptance.
For `conditional-mir`, inspect and justify every assumption. A verified
chain alone cannot establish that those assumptions hold.
Reject `failed`, `skipped` and `indeterminate`. Preserve the command, events
and diagnostics. Even `report.freshness == "fresh"` applies only to the
assumptions file.

The [Action v1 source map and fixtures](action-record.md) describe what
evidence a verifier needs. Require a trusted result for the same
workspace, invocation, configured target, inputs and scope. Check all
required validations, prechecked dependencies, cache origins and the
publication chain against independent digests. Reject any gap or conflict.

## Interpret the verdict

At [the pinned Rattle revision][rules], both
proved and unproved binaries can be published successfully. Without corroboration
even an exit code of zero with `actual_mode="proved"` yields
`indeterminate`. Preserve `report.command.stdout` and `report.command.stderr`
for the original bytes. A `failed` verdict requires [Bazel exit 1][codes] and a
complete event stream for the same build invocation with one failed
completion for the configured target and a matching `BUILD_FAILURE`.
A compiler error and a rejected proof can both produce this result.
Inspect the diagnostics to distinguish them. Interruptions (exit 8),
other exit codes and missing, stale or contradictory failure events
leave the verdict `indeterminate`, including for offline reports.

[codes]: https://github.com/bazelbuild/bazel/blob/9.3.1/src/main/java/com/google/devtools/build/lib/util/ExitCode.java#L43-L52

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
Build diagnostics or inconsistent events also prevent a skipped verdict.
The report preserves the requested mode in all cases.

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
[upstream threat model][trust]. Other sidecar evidence has scope `unknown`. Missing evidence
and an empty list both leave the absence of assumptions unproven.

[trust]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#with-foreign-code

[rules]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L235-L252
[action]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/proofs.bzl#L287-L291
[driver]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/rattle/src/proofs.rt#L513-L609
[publish]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L204-L214
[hosted]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/rattle/src/hosted.rt#L23-L44
[checked]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/checked.bzl#L4-L8

## Corroborate a positive result

For a completed invocation, pass a reviewed `ProofCorroboration` record to
`proof_report`. For a new build, pass `corroboration=lookup_chain` to
`Project.check` or `verify` alongside provenance with `actual_mode="proved"`.
The callback receives `(target, invocation)` after the build generates its ID.
Return the authenticated record for that pair or `None` when unavailable.
Never assign the new invocation to an old record.

Both requested and actual modes must be `proved`. The review flag must be
the boolean `True`. A missing or malformed event stream or conflicting output, digest,
configuration or revision blocks verification even with a successful chain.
For a cache hit, the execution index and cache log must independently agree
on the hit and its original producer. A verified report gets the
`proof.verified` hint. Conflicting evidence gets `proof.review`.
The caller is responsible for authenticating records and review decisions.
Testing uses synthetic evidence only. The record must identify the same workspace,
invocation and target, include the complete planned producer graph, and use a
complete independently authenticated execution index. Its installed mapping
must map every reviewed publication output to the exact local file. Warm cache
hits additionally require the original uncached execution and cache receipt.

A missing review, producer, execution result, publication link, cache lineage,
installed digest or scope leaves the report `indeterminate`. A successful
command, matching assumptions sidecar or forged output text cannot substitute
for those records. Only a complete chain produces `verified`. Read `report.corroboration_scope` for the reviewed guarantee.
A bound conditional sidecar always gives `report.scope == "conditional-mir"`.
A diagnostic flags any disagreement with the guarantee. If the chain publishes
a sidecar but you omit `binary_outputs`, the report warns that the sidecar
was not inspected and gives scope `unknown`. Supply the independent output
record and inspect the assumptions before relying on the result. Empty,
logic-only and unrecognized sidecars also give `unknown`, even when fresh.
For IO harness targets, check the target’s `axioms` attribute because the
list may appear in no record.
If any planned action declares the executable’s sidecar and publication
omits it, the chain is incomplete and the verdict stays `indeterminate`.

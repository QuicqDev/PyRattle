# Inspect proof evidence for a build

Use `proof_report` to record one command and its available provenance. The
factory does not launch a tool. For example, given a configured `Project`
named `project` and a target intended to be proved, capture a normal build.

```python
from uuid import uuid4

from pyrattl.proof import proof_report

target = "//pkg:app"
invocation = uuid4().hex
command = project.invoke("bazel", "build", f"--invocation_id={invocation}", target)
report = proof_report(command=command, target=target, invocation=invocation)
print(report.verdict, report.diagnostics)
if report.verdict != "verified":
    raise RuntimeError("Verification required")
```

This example fails closed. At [the pinned Rattle revision][rules], both
proved and unproved binaries can be published successfully. The factory
has no independently supported proof verdict to consume, so `verified` is
reserved. Even an exit code of zero with `actual_mode="proved"` yields
`indeterminate`. Preserve `report.command.stdout` and `report.command.stderr`
for the original bytes. A `failed` verdict means the command failed and
does not identify a failed theorem.

Enforce opt-in **before** launching an unproved build. Pass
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
carries no guarantee about the native executable. Other scope is `unknown`.

[rules]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L235-L252

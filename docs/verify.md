# Request proof checks for a target

Use a trusted Bazel executable and workspace. Building a target can run
workspace code. Supply one explicit label such as `//example:app` or `//:app`.

```python
from pathlib import Path

from pyrattl.project import Project
from pyrattl.verify import verify

project = Project(Path("/work/demo"), bazel=Path("/opt/bin/bazel"))
report = verify(project, "//example:app")
print(report.verdict)
print(report.command.stderr.decode("utf-8", errors="replace"))
```

`verify` runs a normal Bazel build and passes its command, target, invocation
ID and outputs to the proof report. Inspect `report.events` for raw Bazel
events, `report.diagnostics` for build and evidence issues, and
`report.compiler_diagnostics` for [parsed stderr](compiler_diagnostics.md).
The same event bytes and parsed stderr are available on the build result.
`verify` offers no proof bypass and runs no
standalone Rattle command. The pinned Rattle
[proof attributes](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/proofs.bzl#L298)
and [build rules](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L330)
enable proof checks by default. Target settings can change what gets checked.

A successful build, including a cache hit, leaves the verdict
`indeterminate` without sufficient evidence. The current report supports no
evidence format that establishes `verified`. A `failed` verdict requires a
[confirmed target build failure](proof.md#interpret-the-verdict).
Interrupted builds and incomplete failure reports stay `indeterminate`.
Inspect `report.command` for raw diagnostics.
`skipped` records an explicit unproved request or observed unproved mode. It is
never a successful verification. Reject it whenever proof is required, along
with `indeterminate` and `failed`. Only accept an explicit
`report.verdict == "verified"`. The current adapter does not produce that
verdict from a successful local build. The upstream revision linked here
documents the expected rules.
This call does not establish the workspace revision or tool versions.

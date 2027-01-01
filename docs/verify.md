# Request proof checks for a target

Use a trusted Bazel executable and workspace. Building a target can run
workspace code. Supply one explicit label such as `//example:app` or `//:app`.

```python
from pathlib import Path

from pyrattl.project import Project
from pyrattl.verify import verify

project = Project(Path("/work/demo"), bazel=Path("/opt/bin/bazel"))
report = verify(project, "//example:app")
print(report.verdict, report.scope, report.diagnostics)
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

Without corroboration a successful proved-mode build, including a cache hit, stays
`indeterminate`. A consistent success with a known unproved mode, or
an explicit unproved request with unknown mode, gives `skipped`.
A `failed` verdict requires a
[confirmed target build failure](proof.md#interpret-the-verdict).
Interrupted builds and incomplete failure reports stay `indeterminate`.
Inspect `report.command` for raw diagnostics.

When proof is required, reject all three outcomes. Only a reviewed chain for the
generated invocation can produce `verified`. Even then, require a known
`report.scope` that covers your claim and review `report.diagnostics` and
all assumptions. See the [verification criteria](proof.md#verification-acceptance-criteria).
The linked upstream revision documents the expected rules. This call
does not establish the workspace revision or tool versions.

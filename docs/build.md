# Build a trusted Rattle binary

Use the [external module](external-project.md) with its own workspace root,
a trusted Bazel executable, compiler, configuration, dependencies and caches.
Bazel can execute workspace code and update its own files. Review the target
and local settings before building.

```python
from pyrattl.build import build
from pyrattl.project import Project

project = Project("/opt/rattle/tests/outside", bazel="/usr/local/bin/bazel")
result = build(project, "//:program")
result.command.check_returncode()
if result.program is None:
    raise RuntimeError(result.diagnostics)
completed = result.program.run(timeout=5, cwd=project.root)
```

Pass one explicit label such as `//:program` or `//pkg:program`. Each call
runs a normal `bazel build` with a fresh invocation UUID and a private JSON
Build Event Protocol (BEP) file. The wrapper removes its temporary directory
on return or interruption. Bazel owns the binary, sidecars and intermediate
outputs. The wrapper never copies, replaces or cleans them.

The frozen `BuildResult` retains the target, invocation UUID, command with
raw stdout and stderr, raw BEP bytes in `events`, and wrapper messages in
`diagnostics`. A nonzero exit or insufficient evidence leaves both
`executable` and `program` as `None`. Launch errors, timeouts and invalid
labels raise exceptions. `outputs` contains the validated local default
output paths when available, even if executable selection fails.

## When a program is available

The command must succeed and the complete event stream must match this
invocation and show one successful configured completion for the label.
The [Bazel 9.3.1 schema][bep] reports file sets and inline files without
an executable marker. This adapter supports the [pinned Rattle rule][rule]
for a trusted `rattle_binary`. It requires a reported local executable at
`bazel-out/<configuration>/bin/<package>/<name>` with at most its optional
`.verdict.axioms` list. Bazel may set execute bits on both files. It rejects aliases, empty binaries,
remote-only files and unexpected default outputs. It checks reported lengths
and SHA-256 digests when present. It never searches `bazel-bin`.

A cache hit can be valid. Trust the Bazel installation and output tree,
especially when file metadata is absent. The returned program uses a path
whose contents a later build can change. Keep the tree stable through
execution. A successful build alone establishes no proof status. `BuildResult`
proves only that the adapter observed a successful Bazel invocation and matched
its published outputs. It does not establish that Rattle checked the program,
that a proof was accepted, or that the executable is safe to run. Treat a cache
hit the same way.

For a verification claim, use `Project.check` or `verify` and retain the
returned `ProofReport`. Accept only an explicit `report.verdict == "verified"`
from an independently trusted proof attestation. A successful command, a
non-empty executable, a complete BEP stream, or `fresh` assumptions evidence
never substitutes for that verdict. The current adapter reserves `verified`
and does not produce it from a build alone, so the safe result for an
unattested successful build is `indeterminate`.

This workflow has fake-tool coverage only. Live validation against the
pinned toolchain remains pending.

[bep]: https://github.com/bazelbuild/bazel/blob/9.3.1/src/main/java/com/google/devtools/build/lib/buildeventstream/proto/build_event_stream.proto
[rule]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L204-L252

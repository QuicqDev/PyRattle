# Inspect a local Rattle toolchain

Import discovery explicitly. Running compiled programs through the bridge
never triggers discovery. No compiler installation is required.

```python
from pyrattl.toolchain import discover

report = discover(rattle="./build/rattle")
if report.unsupported_host:
    print(report.unsupported_host)
for tool in (report.rattle, report.antt, report.bazel):
    print(tool.path, tool.status, tool.version, tool.build, tool.detail)
```

Omitted paths use the first executable named `rattle`, `antt`, or `bazel` on
`PATH`. A string or path-like override selects that file relative to the
current directory or by absolute path. Even a bare filename overrides
`PATH`. An invalid override never falls back to another executable.

## Query trusted binaries

By default discovery only looks up files. To query versions, supply explicit
paths to trusted local binaries and enable probing.

```python
report = discover(
    antt="/opt/antt/bin/antt",
    bazel="/opt/bazel/bin/bazel",
    probe_versions=True,
)
print(report.antt.version, report.antt.build)
print(report.bazel.status, report.bazel.detail)
```

Use [native Bazel 9.3.1](cli.md#choose-bazel) for PyRattle. [Bazelisk](https://github.com/bazelbuild/bazelisk#readme)
can download Bazel even for a version query. Rattle's setup instructions
install Bazelisk as `bazel`. A copy installed under that name cannot be
identified by filename. Leave `bazel` unset unless you have verified that
the file is native Bazel.
Version probes skip paths named `bazelisk` and symlinks resolving to that name.
An arbitrary wrapper can still run code or access the
network. Verify the files before opting in. Probes inherit the environment
and working directory, run without a shell with closed input, capture both
streams in memory and have a five-second timeout per tool. No executable
found only through `PATH` is invoked.

## Interpret results

| Status | Meaning |
| --- | --- |
| `missing` | No executable on PATH, or the override does not exist. |
| `unusable` | The selected path cannot be inspected or executed as a file. |
| `unknown` | No probe, timeout, nonzero exit, or unexpected stdout. See `detail`. |
| `detected` | A successful probe printed one recognized version banner. |
| `unsupported` | The detected Bazel version differs from the upstream pin. |

`version` is `None` when unknown. A version string alone establishes neither
binary provenance nor proof validity. `unsupported_host` reports an OS or
architecture mismatch separately. It does not check AVX2, memory, caches
or other [upstream prerequisites](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md).

The checks follow upstream revision `3237c1496bb7566637d2bacf51c67d8c984d4e56`.

- The [Rattle argument parser](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/src/arguments.rt)
  has no version flag. Discovery never executes Rattle or infers its revision.
- [AnTT](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/antt/crates/antt-cli/src/lib.rs#L5953-L5959)
  prints `antt X.Y.Z (build STAMP)` for `--version`. The kernel stamp is
  returned separately as `build`. No AnTT compatibility range is assumed.
- [Native Bazel](https://github.com/bazelbuild/bazel/blob/9.3.1/src/main/cpp/blaze.cc#L1629-L1632)
  prints `bazel X.Y.Z` for `--version`. The comparison uses Rattle's
  [9.3.1 pin](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/.bazelversion).
  Other labels, including development builds, remain unknown.

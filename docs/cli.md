# Run the project CLI

Use Python 3.10 or later with a wheel built from this checkout.
The installed `pyrattl` command and `python -m pyrattl` share the same CLI. Run
`python -m pyrattl --help` or add `--help` after a command. The examples
use isolated mode (`-I`) so the current directory cannot shadow the package.

## Inspect the toolchain

```sh
python -I -m pyrattl doctor
```

This checks the OS, architecture and executable files on `PATH` without
launching any tools.

**The next command runs external programs.** Use `--probe-versions` only
with trusted executables. It runs the selected AnTT and Bazel files with
`--version`. Verify their paths before continuing.

```sh
python -I -m pyrattl doctor --rattle /opt/rattle/build/rattle \
    --antt /opt/bin/antt --bazel /opt/bin/bazel --probe-versions
```

Each explicit path replaces the corresponding lookup on `PATH` and is
relative to the current directory unless absolute. Probing requires an
explicit `--antt` or `--bazel`. Rattle has no version flag at the
[pinned revision](toolchain.md).

`missing` means the lookup failed. `unusable` means the file could not be
inspected or executed. `unverified` means no version was requested or
established. `detected` identifies a recognized version, without establishing
AnTT compatibility. `incompatible` means Bazel differs from the pinned version.

Doctor returns zero when x86-64 Linux matches, all three tools are
executable files and any requested probes return recognized versions
with Bazel matching its pin. Unrequested versions can remain unknown.
A missing optional development tool can therefore cause exit 1 even if
you can run compiled programs. The checks establish no CPU feature,
compiler revision, AnTT compatibility or proof guarantee.

Reports omit paths, target names, environment values, raw tool output,
AnTT build stamps and exception text. Doctor shows recognized numeric
versions. Use the [toolchain API](toolchain.md) for private investigation.

## Choose Bazel

Upstream's own setup and shell examples use Bazelisk installed as `bazel`.
It may download Bazel even for a version query. For the `Project` API and
`--bazel` option, select a separate trusted **native Bazel 9.3.1** executable by path.
This applies to doctor probes and to build, verify and test.
Doctor resolves relative paths from the current directory. Project commands
resolve them from `--root`. An absolute path works in both places.

The CLI refuses to execute a file named `bazelisk` or a link resolving to
that name. Renamed copies and other wrappers can still run arbitrary
code or access the network. Check provenance yourself.

## Create a starter offline

```sh
python -I -m pyrattl init demo
python -I demo/main.py --message "Hello"
```

`init` copies six files from the packaged starter into a new directory
under an existing parent. It refuses existing destinations and runs no
template code. A write failure can leave a partial directory. Check the
generated README and MODULE.bazel before building. The Python example
uses a stand-in by default. The optional `//:program` build needs a
trusted [external Rattle module and compiler](external-project.md).
The starter expects that module at `../rattle` relative to the new directory.

## Run a project command

```sh
python -I -m pyrattl build --root demo --bazel /opt/bin/bazel //:program
python -I -m pyrattl verify --root demo --bazel /opt/bin/bazel //:program
python -I -m pyrattl test --root my-project --bazel /opt/bin/bazel //pkg:checks
```

Use a workspace with a declared test for the last command. Each call
uses [Project](project.md) with one explicit local label. The root defaults
to the current directory. Relative Bazel paths start at that root. Supply
a trusted executable every time. These commands launch Bazel directly
without discovery or version probes. Bazel can execute workspace code,
fetch dependencies and write caches. It inherits the environment and
capture is unbounded. Use `--timeout SECONDS` to change the 300-second
process timeout.

| Command | Exit 0 requires |
| --- | --- |
| [build](build.md) | Bazel success and a confirmed executable. The CLI does not run it. |
| [verify](verify.md) | A verified proof verdict. Current evidence leaves successful builds indeterminate, so expect exit 1. |
| [test](testing.md) | A passed or cached result. The status distinguishes cache use. |

Exit 1 indicates a failed check, insufficient evidence or an operational
error such as a launch failure or timeout. Exit 2 indicates invalid usage.
Help and successful initialization exit 0. Inspect the corresponding
Python result locally for detailed diagnostics before sharing any logs.

## Investigate a failure privately

Use `pyrattl --version` for the installed package version. The CLI does
not save a log. To inspect Bazel's error, rerun the operation in a private
Python session with the same trusted root, native executable, target and
timeout. This runs Bazel again and can change the workspace or caches.
The Python API runs the executable you supply without the CLI's Bazelisk
name check.

```python
from pyrattl import Project

project = Project("demo", bazel="/opt/bin/bazel", timeout=300)
result = project.build("//:program")
result.command.returncode
result.diagnostics
result.command.stderr
```

If Bazel exits successfully but PyRattle cannot confirm an executable,
`result.diagnostics` explains why, even when stderr is empty. Keep these
diagnostics private too.

For `verify`, use `project.check("//:program")`. For `test`, use
`project.test("//pkg:checks")` with your declared test label. Inspect
`result.command.stdout` too if stderr is empty. Both are raw bytes and
can contain credentials, paths or source text. Keep them out of shared
logs and bug reports. A nonzero Bazel exit without events gives no test
outcome. Investigate the Bazel failure first.

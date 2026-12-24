# Using Rattle from an external Bazel project

For [PyRattle #18](https://github.com/QuicqDev/PyRattle/issues/18), we reviewed
[anthropics/rattle at `3237c1496bb7566637d2bacf51c67d8c984d4e56`][example].
The example documents one check, `bazel build --nobuild :program`.
For Python, the usable handoff is a trusted executable from a separate,
successful build. The checkout also supports [invoking Bazel](build.md)
and [inspecting proof evidence](proof.md).

**Evidence level** — source inspection and file comparison only. We have
not run Bazel analysis, bootstrapped the compiler, built the target or run
the resulting program. The commands below are specific to this revision.

## Reproduce the source check offline

Run `python -I scripts/check_pins.py` to compare [the pins](../tools/pins.json)
with the support guide, starter Bazel version and manifest. PR and release
tests run this check. Stop promotion on any mismatch. Before accepting an
external checkout, also verify its Git revision, module Bazel version and
all listed sources with the command below.

Start at the PyRattle repository root. Set `upstream` to the root of an
existing upstream Git checkout containing the `rattle/` subdirectory.
This reads the current files without changing branches, fetching dependencies
or running upstream code. It requires Git and Python 3.10+.

```sh
upstream=/absolute/path/to/anthropics-rattle
python -I scripts/check_pins.py --upstream "$upstream" || exit 1
```

Expect exit status zero and `External project pins match`. A different revision stops the
check before hashing upstream files. Missing or modified files fail the comparison.
The [manifest](../tools/external-project.sha256) covers the fixture inputs
and supporting sources cited here. It cannot establish the integrity of the
whole checkout, local configuration, downloaded dependencies or compiler.

## How the example is wired

Run Bazel **inside `rattle/tests/outside`**. That directory is its own
module root, even though it lives in the upstream tree.

- [MODULE.bazel][module] declares `bazel_dep(name = "rattle")` and uses
  `local_path_override(module_name = "rattle", path = "../..")`. The path
  resolves to the directory containing [Rattle's MODULE.bazel][rootmodule].
  The dependency has no version pin of its own.
- [.bazelversion][version] selects Bazel 9.3.1 through Bazelisk.
  [.bazelrc][rc] optionally imports `%workspace%/../../user.bazelrc`.
  Review local settings before use. When moving the example, adjust both
  paths or drop the optional import. Keep the upstream tree intact.
  The [Rust toolchain registration][rust] is a dev dependency of Rattle.
  A different root selects its own Rust compiler if needed.
- [BUILD.bazel][build] loads `rattle_binary` from `@rattle//bazel:rules.bzl`
  and declares `name = "program"` with `deps = ["@rattle//library/std"]`.
  The [macro][binary] selects `src/main` and [adds core][defaults].
  Here [src/main.rt][main] contains only `fn main() {}`.

## Check, build and run separately

Use a trusted disposable checkout for these steps. Even analysis can load
repository rules, fetch dependencies and write Bazel caches or a lockfile.
[Upstream][setup] specifies x86-64 Linux with AVX2, 16 GiB RAM, about
10 GB disk, network access, gcc and Bazelisk installed as `bazel`.
[Bootstrapping][bootstrap] is separate and requires 32 GiB RAM.
For PyRattle’s `--bazel`, use [native Bazel 9.3.1](cli.md#choose-bazel)
instead of the upstream Bazelisk launcher.

```sh
cd "$upstream/rattle/tests/outside" || exit 1
bazel build --nobuild :program || exit 1
```

This is the [upstream check][module] for module resolution and target
analysis. Success produces no new executable and establishes neither
successful compilation nor proof checking. A pre-existing output can be stale.

For a full build, first supply a trusted, compatible compiler at
`$upstream/rattle/build/rattle`. The [rule's compiler attribute][attr]
uses a [label flag][flag] whose default [copies that file][compiler].
With default settings, the following commands follow from the executable
rule. They remain untested here.

```sh
bazel build :program || exit 1
bin_dir=$(bazel info bazel-bin) || exit 1
test -x "$bin_dir/program" || exit 1
```

Use the same workspace and build configuration for both Bazel commands.
The [publish action][publish] names the file after the target, and
[DefaultInfo][outputs] exposes it as the executable. In this root package
the usual convenience path is `bazel-bin/program`. After success, pass
the absolute path and SHA-256 to the [isolated execution step](live-validation.md#isolated-execution-3-4-14-18-24-67-71).

```sh
sha256sum "$bin_dir/program" || exit 1
```

In the offline sandbox with `pyrattl` installed, set `program` to the
verified copy’s absolute path. Require exit zero and both streams empty.

```sh
python -I -c 'import sys, pyrattl
result = pyrattl.run_bytes(sys.argv[1], timeout=5)
if result.stdout or result.stderr:
    raise SystemExit("unexpected program output")' "${program:?}"
```

Alternatively, `bazel run :program` requests a build and execution through
Bazel. Expect no application output from the empty main. This fixture
cannot exercise text or JSON round trips. Those require a program such as
the [integration runner's cat fixture](integration.md).

## Limits of the artifact contract

The [default is proved][proved]. The [binary rule][outputs] invokes a
verdict and exposes validation actions in that mode. This example supplies
no axioms, so it declares no `program.verdict.axioms` file. Neither that
conditional list nor internal verdict files, logs or Bazel cache paths
provide a general proof report for PyRattle. The executable name alone
cannot distinguish proved and unproved builds. Record the source revision,
compiler provenance, configuration and build result separately. Recheck the
rules and perform live validation before relying on another revision.

[example]: https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/outside
[module]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/outside/MODULE.bazel
[rootmodule]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/MODULE.bazel
[version]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/outside/.bazelversion
[rc]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/outside/.bazelrc
[rust]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/MODULE.bazel#L50-L54
[build]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/outside/BUILD.bazel
[binary]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L463-L480
[defaults]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L390-L399
[main]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/outside/src/main.rt
[setup]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#L30-L38
[bootstrap]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#L53-L62
[attr]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L299
[flag]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/BUILD.bazel#L8-L14
[compiler]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/BUILD.bazel#L4-L12
[publish]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L204-L214
[outputs]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L235-L252
[proved]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/proofs.bzl#L298

# Incremental development trials

Use an explicit Bazel executable and a trusted workspace. Running a Bazel
target executes project code. Pass the base label, without the `.dev` suffix.

```python
from pyrattl.incremental import check_incremental
from pyrattl.project import Project

project = Project("/work/my-crate", bazel="/opt/bin/bazel", timeout=120.0)
trial = check_incremental(project, "//pkg:lib", prefix="io-read")
print(trial.target, trial.prefix, trial.command.returncode)
print(trial.command.stdout, trial.command.stderr)
```

This runs `bazel run //pkg:lib.dev -- --only io-read`. Omit `prefix` to run
`bazel run //pkg:lib.dev`. A prefix uses Rattle's AnTT spelling, with hyphens
between path components. The wrapper accepts ASCII letters, digits,
underscores and hyphens, with no leading hyphen. An empty prefix or invalid
target raises `ValueError` before launch.

A prefix can select several functions. Rattle may also check their callees.
For an inventory you already have, `trial.matching_candidates(["io-read",
"io-read_all", "io-write"])` returns `("io-read", "io-read_all")`. This
filters names only. It cannot establish which functions ran.

The [upstream trial](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/dev.bzl)
doesn't enumerate successful matches. `trial.matching_functions` is `None`
(unknown) unless a failed command reports the exact
[no-match diagnostic](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/rattle/src/sources.rt)
for this prefix on stderr, in which case it is `()`. Inspect the raw byte
streams for diagnostics even when Bazel exits successfully. Nonzero exits
also return a result. Launch errors and timeouts propagate.

Every call invokes Bazel. Rattle manages its own incremental cache. Python
neither reuses trial results nor validates cached evidence. **A trial gives
no proof verdict**, even for a selected function, a cache hit or a zero exit.
Use a normal verified build for verification.

## Compare repeated trials with empty state

Opt in with `IncrementalTrials` in a trusted, disposable workspace. Each
`compare` executes the target twice. Prepare the files below for your
crate, including the actual dependencies, configuration and toolchain
inputs used by Bazel. Paths are absolute or relative to the project root.

```python
from pyrattl.incremental import IncrementalTrials, TrialComparison

def inspect_pair(pair: TrialComparison) -> None:
    print(pair.repeated.target, pair.repeated.prefix, pair.input_sha256)
    print(pair.differences, pair.diagnostics)
    for run in (pair.repeated, pair.fresh):
        print(run.command.returncode, run.matching_functions)
        print(run.command.stdout, run.command.stderr)

files = ["pkg/lib.rt", "dep/lib.rt", "pkg/BUILD.bazel", ".bazelrc", "tools/rattle"]
with IncrementalTrials(project, "//pkg:lib", inputs=files) as trials:
    inspect_pair(trials.compare(prefix="io-read"))  # seed the repeated state
    inspect_pair(trials.compare(prefix="io-read"))  # unchanged
    # Apply one controlled edit here, then repeat this call after each edit.
    inspect_pair(trials.compare(prefix="io-read"))
    inspect_pair(trials.compare(prefix="io-write"))  # change selection
```

For a live experiment, keep the session open and edit one input at a time.
Try a source change that produces a diagnostic, undo it, then do the same
for a dependency. Change a build setting and switch the configured
toolchain in the disposable workspace. Repeat each selection unchanged,
and include a prefix with no matches. Compare both raw streams and exits
at each step. The harness itself edits no project files. Run sequentially
with a stable environment and no concurrent writers.

The pinned [Bazel run command](https://github.com/bazelbuild/bazel/blob/9.3.1/src/main/java/com/google/devtools/build/lib/runtime/commands/RunCommand.java)
accepts `--run_env=RATTLE_DEV_STATE=<absolute directory>`. The pinned
[development script](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/dev.bzl)
uses this directory for its lock, logic hashes and theorem cache. One
directory persists across selections until the context exits. Each
fresh run starts with a separate empty directory that is removed afterwards.
The first pair starts empty on both sides. **Fresh applies only to Rattle's
development state.** Both runs use the same Bazel workspace, build caches,
target and prefix. A new Python `Project` alone would leave the usual
development cache in place.

- `input_sha256` records pre-run content hashes for the declared regular
  files and the configured Bazel executable. Both calls recheck those
  files afterwards. Missing or unreadable inputs raise an exception.
  The list cannot discover transitive inputs, environment changes, edits
  reverted between reads or the compiler behind a launcher automatically.
- `diagnostics` flags changed inputs, nonzero exits, the no-tests message,
  unequal logic hashes, missing locks and missing or empty logic files.
  It also flags a missing or empty `theorem.cache` after a successful trial
  with tests, following the upstream regression test. Treat flagged pairs
  as inconclusive even if both outputs agree.
  State files can survive earlier trials and cannot attest to a cache hit
  or a complete execution. Inspect messages such as “has no tests to prove.”
- `differences` lists unequal exit codes, byte streams and observed match
  information. Investigate any difference before relying on the observation.
  Bazel progress, timing and paths can differ independently of the selected
  functions. Equal output can hide stale internal state or identical failures.

The harness never accepts cached output as evidence or supplies a proof
verdict. The offline suite simulates a stateful tool, including deliberate
stale reuse. Live acceptance with the pinned toolchain remains pending.

## Run the pinned comparison

Use a **disposable writable copy** of the pinned upstream tree with
`rattle/build/rattle` prepared, Bazel 9.3.1, and the PyRattle wheel installed.
Before starting the timed trials, fetch and build the Bazel prerequisites
for the development target in that copy. Use the same Bazel executable,
configuration and caches as the trials. Each Bazel invocation has a
1,800-second timeout, including any downloads and builds on a cold cache.

Run the comparison from this checkout. Choose a new report directory
outside the workspace.

```sh
python -I integration/incremental_run.py \
    --root /scratch/upstream/rattle --bazel /opt/bin/bazel \
    --report /scratch/trials
```

The script creates temporary packages modeled on the pinned
[development test](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/prover/dev/check.sh).
It runs 11 pairs sequentially. After two unchanged selections, a bad body
must produce a diagnostic for `same`. Selecting `sample` excludes that body,
while `sa` includes both candidates. After restoration, a changed dependency
contract must also cause a diagnostic in `same`. The remaining pairs restore
the dependency, change `needs_type_depth`, request an absent prefix and
return to `same`. Add `--alternate-compiler /path/to/second/rattle` for a
twelfth pair using the Bazel `//bazel:rattle` label flag. This requires a
distinct compatible compiler. Without one, the toolchain change is skipped.
Bazel may build substantial prerequisites and retain its own outputs.

Each step writes raw streams and `comparison.json` before checking the pair.
Review raw differences even on success. The script compares stdout, exits,
match information and stderr from the first Rattle `error:` or `note:`
header onward, allowing Bazel progress to vary. A successful trial must
have no error header, and an expected failure must include one.
Unexpected failures, missing state, input drift and mismatches stop the run.
The recorded digests cover
the fixture, launchers, compiler inputs and selected Bazel files. Keep the
rest of the workspace and environment fixed. No trial establishes coverage,
a cache hit or a proof verdict.

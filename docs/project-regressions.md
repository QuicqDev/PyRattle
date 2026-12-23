# Check project behavior offline

Run the regression suite from the repository root on POSIX with Python 3.10
or later. It needs a temporary directory where scripts can execute.

```sh
PYTHONPATH=src python -m unittest discover -s tests -p test_project_regression.py -v
```

Each test gives `Project` an explicit fake Bazel executable and a temporary
workspace. The child writes a small [Bazel Build Event Protocol][bep] JSON
stream to the requested path. The tests use default output groups, named
file sets, local file URIs and test summaries. The fake deliberately prints
`verified` even on failure.

- Check `build(project, target).program` before running anything. The suite
  runs the returned program and checks that leftover or ambiguous files
  cannot supply a replacement. Reusing unchanged files with old timestamps
  simulates a cache hit. Each invocation must identify its outputs again.
- Inspect the command exit status and raw streams for failures. A native test
  failure has its own test summary. Compiler diagnostics may contain invalid
  bytes or lack a source position.
- Check `verify(project, target).verdict` before relying on a result.
  Successful builds remain `indeterminate` without independent proof evidence.
  A failed command yields `failed`. Requesting an unproved report requires
  `allow_unproved=True` and leaves a visible `skipped` verdict.
- The [pinned binary rules][rules] can publish a sibling
  `program.verdict.axioms`. The suite supplies independent fixture digests
  to `proof_report` and checks that only matching [assumptions](assumptions.md)
  are exposed. Fresh conditional MIR assumptions leave native code and the
  linker trusted.

The fixture simulates the root label from the [external project](external-project.md).
Its native test target and failure diagnostics are synthetic. Live acceptance
still requires the pinned toolchain, including a repeat build, compiler and
proof failures, and a separate native test target.

[bep]: https://github.com/bazelbuild/bazel/blob/9.3.1/src/main/java/com/google/devtools/build/lib/buildeventstream/proto/build_event_stream.proto
[rules]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L235-L292

## Exercise the external workflow

Run the acceptance CLI with fixture executables on POSIX, without Bazel or
Rattle, from the repository root. This also works with the installed wheel
using `python -I` in place of `PYTHONPATH=src python`.

```sh
PYTHONPATH=src python -m unittest discover -s tests -p test_project_acceptance.py -v
```

**Live acceptance is pending.** For a live run use a trusted, disposable
Linux environment meeting the [external project's requirements](external-project.md).
Supply a trusted [native Bazel 9.3.1](cli.md#choose-bazel) executable,
an existing compatible compiler at
`$upstream/rattle/build/rattle`, and the [prepared standard libraries](compiler.md)
from the same build. Install the wheel first. The runner creates a fresh
external module under the output directory and points it at that Rattle
checkout. It uses Bazel 9.3.1, limits Bazel to two concurrent jobs and
omits the example's optional user configuration import. Individual proof
actions can still use many threads and substantial memory. Review system
and home Bazel configuration, tool overrides and credentials beforehand.
Bazel can fetch dependencies, execute code and modify caches.

**Passing `--allow-unproved` authorizes both the unchecked Bazel binary
and standalone compilation.** Even safe code can corrupt memory when
proofs are skipped. The runner executes the native test through Bazel.
It never launches the published binaries.

```sh
set -eu
upstream=/absolute/path/to/anthropics-rattle
test "$(git -C "$upstream" rev-parse HEAD)" = 3237c1496bb7566637d2bacf51c67d8c984d4e56
manifest="$PWD/tools/external-project.sha256"
(cd "$upstream/rattle" && sha256sum --check --strict "$manifest")
python -I integration/project_acceptance.py \
    --bazel /absolute/path/to/native/bazel --rattle-root "$upstream/rattle" \
    --libraries "$upstream/rattle/bazel-bin/library" \
    --out "$PWD/acceptance-results" --timeout 1800 --allow-unproved
```

Choose a new output path with an existing parent. The timeout applies to
each command. The checkout checks above cover selected source files.
Independently record compiler provenance, host, tool versions and local
configuration. The CLI trusts the supplied tools and libraries.

The runner uses `Project.check` for each Bazel build. Without a trusted
provenance index, the reports must leave freshness unbound and the actual
mode unknown. Native test results must match the new invocation and a
configured target in the recorded event stream.

A zero exit requires all of these observations in sequence.

- `first` and `repeat` build `//:program` from the empty main. Each needs
  its own invocation and usable default executable. The repeat requires
  identical path and SHA-256 plus a [Bazel action summary][bep] with zero
  executed actions (zero can be omitted in protobuf JSON). This checks
  local reuse. Remote cache hits count as executed. Both proof verdicts
  must remain `indeterminate`.
- `invalid` and `proof` require failed target completions, matching
  invocations and build failures without published programs. The former
  reproduces the missing colon in [upstream's syntax fixture][syntax].
  The latter asks `main` to [prove false][claims] and requires the
  indented [goal line][goal] for `prove!` in that diagnostic. Both reports
  say `failed`. The diagnostics distinguish the two causes.
- `skip` builds a separate `proved = False` target. Its explicitly
  requested mode yields `skipped`. The report cannot independently
  attest which actions ran.
- `native` requires one uncached failed run, Bazel status 3 and the
  [harness message][runner] for the named test returning an error.
  Both the attempt and summary must be present and agree on zero cache
  hits, including remote hits.
- `standalone` compiles the same invalid file with proofs skipped.
  The [standalone CLI][finish] must return [exit status 1][failure].
  Both compiler paths must report an error expecting a colon in that
  file at line 1, column 18 with no code. The checks accept workspace
  relative and absolute spellings and reconstruct stderr byte for byte.

The CLI stops at the first mismatch. Each completed command has a case
directory with `command.json` (arguments, working directory and exit
status), raw `stdout` and `stderr`, and the Bazel event stream when
present. Inspect `diagnostics.json` for parsed compiler fields and
`report.json` for build or test outcomes. Launch errors and timeouts may
leave incomplete directories. Keep the workspace and logs private.
Events and streams can contain sensitive paths, environment values and
untrusted text. A passing run establishes no verified proof verdict.

[syntax]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/errors/syntax.stderr
[claims]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/prover/claims.sh
[runner]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/run_tests.sh
[goal]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/proving/proof-terms/src/terms/text.rt#L172
[finish]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/src/lib.rt#L51-L59
[failure]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/library/third_party/rust/std/src/process.rt#L41

# Validate the pinned Rattle build and fixtures

**Live results pending.** Use this checklist to collect one reproducible
record per reviewed revision. A preflight, stand-in or source review cannot
establish that any of these builds or real fixture tests passed.

## Offline screen for bootstrap (#1)

From a reviewed PyRattle checkout with its matching installed wheel and
Python 3.10+, supply an existing directory on the intended build filesystem.

```sh
python -I -B scripts/rattle_preflight.py /absolute/build/directory
```

Exit 1 lists blockers. Exit 0 means only that the observations cleared
these conservative thresholds. The script reads local metadata and uses
[toolchain discovery](toolchain.md) without probes. It never runs the tools,
installs software or checks network access.

- Require x86-64 Linux and AVX2. The CPU flag record count can exceed
  the job's CPU allocation. Check affinity and quotas separately.
- Require at least 32 GiB in Linux MemTotal and in any visible hard cgroup
  limit. Kernel reservations can put a nominal 32 GiB machine below this
  threshold. The script walks the current process's ancestors on standard
  v2 or v1 memory mounts. Unknown limits block the screen. `max` means no
  finite cap was observed. Namespaces can hide tighter limits. Confirm
  actual available RAM, competing jobs and host limits with the operator.
- Allow at least 10 GB free, upstream's approximate starting point.
  Budget extra for dependencies, caches, temporary files and logs. Check
  each filesystem and quota. Ordinary use calls for 16 GiB RAM. For
  bootstrap upstream estimates four to six hours on 12 cores.
- PATH entries identify candidates only. Independently verify provenance,
  versions, GNU utilities, Bash 4.4+, coreutils 8.31+, GCC, rustup and
  Bazelisk installed as `bazel`. Check `/bin/bash` too. The measurement
  commands below also use GNU time at `/usr/bin/time`. Rattle and AnTT
  are bootstrap outputs.

## Stage 1 storage failure (#139)

On 2026-12-23 the unseeded experiment at the pinned revision exited 1
after 10 h 22 min. The build, home, temporary files and logs shared a
6 GiB tmpfs. The final sample recorded 6,420,033,536 of 6,442,450,944
bytes used. After reporting 418 pieces, the [assembly pipeline][assemble]
failed writing `bootstrap.work/executable` with `basenc: write error: No
space left on device`. The broken pipes followed that write failure.
The job recorded zero OOM kills and never reached Stage 2.

Replaying only the pinned decoder (lines 118–120) against read-only
copies of the saved pieces on disk produced 110,821,376 bytes with SHA-256
`afa2ab2610a69e38f57c0628b600283de3cd6e138a14242dfe8e93715982b764`.
The entire 52,228,096-byte partial file matched the prefix with `cmp -n`.
This isolates the storage failure. The replay output was never executed
and supplies no evidence of stage equality.

Use an adequately provisioned disk-backed build volume. Run the screen
inside the job after mounting it and preparing dependencies. Checking
the checkout's parent can miss a smaller mount at `rattle/build`.
Keep logs on a separate volume so a full build filesystem cannot truncate
the failure record. Start a fresh unseeded run for validation.

[assemble]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bootstrap/assemble.sh#L116-L122

## Trusted build host (#1, #14)

Use a disposable, unprivileged job with no credentials, agent sockets,
metadata service, OIDC or publishing access. Enforce CPU, memory, disk and
wall-time limits over the whole process tree. Give the job fresh private
home, temp, AnTT, Cargo, rustup, Bazelisk and Bazel stores. Disable shared
and remote caches. Never import PR artifacts or caches. Review rc files,
environment overrides and dependency sources. Permit only required build
downloads. Even a Bazel version query can download code.

Use Bash from the reviewed PyRattle root. Set `upstream` to an absolute
fresh full checkout of [anthropics/rattle][upstream] and `record` to an
empty private absolute directory outside both trees. Check both revisions
against independent approvals. Save the shell transcript, working directory,
exact commands, UTC timestamps, statuses and separate stdout and stderr
per step, including on failure. Exclude secrets. Stop on any mismatch.

```bash
set -euo pipefail
umask 077
pyroot=$PWD
module="${upstream:?}/rattle"
test -d "${record:?}"
git rev-parse HEAD
git -C "$upstream" rev-parse HEAD
test "$(git -C "$upstream" rev-parse HEAD)" = 3237c1496bb7566637d2bacf51c67d8c984d4e56
changes=$(git -C "$upstream" status --porcelain --ignored --untracked-files=all)
test -z "$changes"
test -d "$upstream/x86-model"
test ! -L "$module/build"
(cd "$module" && sha256sum --check --strict "$pyroot/tools/external-project.sha256")
uname -a
lscpu
ulimit -a
python -VV
/bin/bash --version
env --version
gcc --version
(
    cd "$upstream/antt"
    rustup --version
    rustup target add x86_64-unknown-linux-musl
    rustup show active-toolchain
    rustc -Vv
    cargo -V
)
(
    cd "$module"
    mkdir -p build
    bazel --version
    sha256sum bootstrap.sh bootstrap/steps.sh ../antt/rust-toolchain.toml .bazelversion
    df -B1 . build "$HOME" "${TMPDIR:-/tmp}" "$record"
    du -sb "$upstream"
    python -I -B "$pyroot/scripts/rattle_preflight.py" "$PWD/build"
    date -u +%FT%TZ >"$record/bootstrap.start"
    status=0
    /usr/bin/time -v -o "$record/bootstrap.time" ./bootstrap.sh \
        >"$record/bootstrap.out" 2>"$record/bootstrap.err" || status=$?
    printf '%s\n' "$status" >"$record/bootstrap.status"
    date -u +%FT%TZ >"$record/bootstrap.end"
    df -B1 . build "$HOME" "${TMPDIR:-/tmp}" "$record"
    du -sb "$upstream"
    if (( status != 0 )); then exit "$status"; fi
    python -I -B "$pyroot/scripts/check_bootstrap.py" "$module" "$record"
    diff --recursive --brief build/stage4 build/stage5
    cmp build/stage5/rattle build/rattle
    sha256sum build/rattle build/cargo/release/antt
    build/cargo/release/antt --version
    du -sb build
)
```

Require [nightly-2026-08-15][rust] in AnTT and Bazel 9.3.1 in the
module. Capture Bazelisk's own version and digest from its distribution
record. The [bootstrap script][bootstrap] removes previous stages. Use no
seed argument. Require stages 0 through 5, the stage equality message
and matching final digest. Silence for an hour can be normal. Identify
Rattle by revision and digest because it has no version flag. Stage
equality gives no theorem about the compiler.

The offline checker requires a zero exit record, ordered stage markers, the
pinned equality message and a final SHA-256 line matching the executable.
It cannot authenticate logs or distinguish a seeded run. Keep the command
transcript and independent stage comparisons. Check ignored files before
starting because Git normally hides `rattle/user.bazelrc` and `rattle/build`.
An interrupted run can leave Cargo state even when the script deletes the
stage directories. Preserve failure records outside the job and restart
trusted validation with a fresh checkout, stores and record. Never restore
an experimental checkpoint into a trusted job.

Save elapsed time and peak RSS from GNU time. Also capture whole-job
peak memory from a fresh dedicated cgroup (v2 `memory.peak`) and monitor
used bytes on dedicated build and cache volumes before, during and after
bootstrap. Record sampling interval, peak observed growth and final delta.
RSS can miss concurrent usage and final sizes can miss temporary peaks.
Keep resource logs even on OOM or timeout. Mark missing measurements.

## Build separate executables (#2, #4, #18, #67, #71)

From the same PyRattle root, keep upstream defaults and review the
[cat target][cat] and [proof setting][proofs]. Reject unproved builds,
disabled checks or validations, unexpected overrides and stale outputs.
Capture effective options, inputs, build IDs, action logs and validation
results. Keep Bazel diagnostics separate from fixture streams.

```bash
(
    cd "$module"
    bazel build --announce_rc --run_validations //tests/programs/cat:cat \
        >"$record/cat.build.out" 2>"$record/cat.build.err"
    bin=$(bazel info bazel-bin)
    test -x "$bin/tests/programs/cat/cat"
    sha256sum "$bin/tests/programs/cat/cat"
)
```

Record the absolute path for transfer to the isolated execution job. A successful default build
alone leaves the [PyRattle proof verdict](proof.md) indeterminate.
For each additional fixture follow the linked build section, stopping
before execution. Record absolute paths and SHA-256 immediately after
each successful build, before changing configuration.

| Issue | Build and required artifact |
| --- | --- |
| #18 | [External module](external-project.md) in `$module/tests/outside`. Require both `bazel build --nobuild :program` and `bazel build :program`. Only the latter produces `$(bazel info bazel-bin)/program`. |
| #4 | [Word count](../examples/word_count/README.md) from the fresh destination step. Keep `bazel-bin/examples/word_count/word_count`. Retain the license and notice review before redistribution. |
| #67 | [zlib](zlib.md) with `--define=variant=faster`. Keep both compressor and decoder. |
| #71 | [Protocol v1](protocol.md) from the fresh byte_count destination step. Keep `bazel-bin/examples/byte_count/byte_count`. |

## Isolated execution (#3, #4, #14, #18, #24, #67, #71)

Use a separate disposable offline sandbox following [trusted integration](trusted-integration.md).
Verify the approved PyRattle commit, wheel digest and each transferred
executable against independent records. Use immutable files and fresh
private working state for each check. Only the cat runner performs its own
revision and digest checks. Run it exactly as linked with the approved
cat hash. Require both [bridge tests](integration.md) to exit successfully
with exact multiline text and equal Unicode JSON values. Echo tests
transport only.

From the reviewed PyRattle root with the verified wheel installed, set
the variables to absolute verified paths. Run each check under the same
external isolation and limits. For fragmentation require Linux strace and
permission to trace the child within the sandbox.

```bash
set -euo pipefail
python -I -c 'import pyrattl, sys
r = pyrattl.run(sys.argv[1], timeout=5)
if r.stdout or r.stderr: raise SystemExit("unexpected output")' "${program:?}"
python -I examples/word_count/count.py "${word_count:?}" "snow  雪 falls"
python -I examples/word_count/count.py "$word_count" ""
python -I integration/zlib_run.py --required --compress "${compress:?}" --decompress "${decompress:?}"
python -I tests/test_protocol.py --binary "${byte_count:?}"
python -I tests/test_adapter.py --binary "$byte_count"
python -I -m unittest discover -s tests -p test_fragmentation.py -v
python -I protocol/fragmentation/check.py --protocol protocol --rattle "$byte_count" --show-reads
```

Require empty external output, word counts `3` and `0` each followed by LF,
and [zlib](zlib.md) interoperability in both directions for empty, all-byte
and multi-buffer data including invalid-stream exit 2 and checked exception.
Require the [typed adapter](adapter.md) to agree with the reference on
the shared fixtures and reject invalid calls.
Require the [fragmentation](fragmentation.md) negative controls to detect
chunk sensitivity and the live trace to confirm actual reads. Save the
reported read sizes, including EOF, with the command log. Compare both
implementations' decoded replies and exit codes across unsplit, bytewise,
UTF-8 and delimiter splits and incomplete EOF.

Record host, Python, fixture hashes, command logs and case counts per issue.
Fail on missing evidence, skipped or zero tests, unexpected status or bytes,
trace mismatch, timeout or resource exhaustion. Keep incomplete runs pending.
Discard hosts and caches after collecting reviewed evidence.

[upstream]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md
[rust]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/antt/rust-toolchain.toml
[bootstrap]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bootstrap.sh
[cat]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/programs/cat/BUILD.bazel
[proofs]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/proofs.bzl#L298

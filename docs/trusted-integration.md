# Trusted Rattle integration

This command runs the committed bridge tests against a digest-approved Rattle
`cat` executable. The build and execution stages are separate. A trusted build
job produces the executable and records its SHA-256. This runner verifies the
approved commit, its own source, and the fixture digest, then executes the
committed `integration/run.py`. It never downloads, compiles, restores a PR
artifact, or publishes anything.

## Acceptance criteria and status

- **Trusted revisions and real tests.** The runner checks HEAD and the
  runner bytes, reads the committed [bridge suite](integration.md), and
  hashes a private copy of the executable before running it. A stand-in
  such as system cat exercises only the harness. Real runs remain pending.
- **Cache and credential isolation.** Follow the [separate build procedure](live-validation.md).
  The operator must use a fresh mode-0700 directory on a private build
  volume with no symlinks. Partition AnTT and Bazel stores by the full
  upstream revision, PyRattle revision and digest of the reviewed input
  manifest (toolchain, dependencies, flags and sources). Never reuse a
  job directory, enable remote caches or import PR artifacts. Only the
  trusted build account may write there. Upstream warns that
  [forged caches can bypass checks](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md#security-considerations).
  Execution uses an allowlisted environment and fresh scratch space.
  No build cache is transferred.
- **Isolation and limits.** The command below requires bubblewrap. It uses
  private namespaces including PID and network, a new session, dropped
  capabilities, read-only runtime and inputs, and a fresh temporary filesystem.
  Without the flag the suite has host access. Use that mode only for trusted
  controls. CPU time, virtual memory, regular file size and open files are
  limited per process. The wall timeout kills the process group. The PID
  namespace also contains detached children. Use an external supervisor
  for aggregate CPU, memory, process count, logs, disk and job lifetime.
- **Evidence.** Require exit zero, `sandbox` equal to `bubblewrap`,
  `network_isolated` true, and passing input verification and execution.
  The JSON records individual unittest IDs in `passed`, `failed` and
  `skipped`. A skip, zero tests, incomplete report or suite error fails
  the run. The build stage is always `not_run`. Review its independent
  evidence separately.

## Prepare and verify the job

Use an independently reviewed full PyRattle commit and a clean wheel built from
that same commit. Check the runner source and host before launching it. Use an
unprivileged disposable x86-64 Linux host with AVX2, Python 3.10+,
user namespaces, Git, prlimit and bubblewrap under `/usr/bin`. Review
the system runtime trees and Python base installation mounted read-only.
Prepare a fresh private results directory outside the sandbox. Keep credentials, agent sockets,
cloud metadata, OIDC, publishing access, and PR-writable storage away from the
job. The runner cannot authenticate the supplied commit, wheel, fixture, or
Rattle proof. Those approvals remain independent operator responsibilities.

Before transferring the artifact, rehearse with a known local echo executable and its SHA-256. Use the same
sandbox settings as the real run. Repeat with a deliberately wrong digest and
require `fixture SHA-256 mismatch` before tests start. Verify non-root identity,
empty scratch state, read-only inputs, absent host sockets and build stores, no
network, and resource limits. Discard rehearsal state and repeat controls with
the real fixture. Discard the host and caches after completion or interruption.

## Run from the checkout root

```sh
/usr/bin/env -i PATH=/usr/bin:/bin LC_ALL=C.UTF-8 \
  /opt/test-venv/bin/python -I -B scripts/trusted_integration.py \
  --trusted-revision "${APPROVED_COMMIT:?}" \
  --cat /opt/fixtures/rattle-cat \
  --cat-sha256 "${APPROVED_CAT_SHA256:?}" \
  --result-json /private/results/trusted-integration.json \
  --cpu-seconds 30 --memory-mib 512 --file-mib 16 --timeout 30 \
  --require-network-isolation
```

Capture commit, wheel and fixture digests, host platform, exact command, UTC
start/end times, exit status, JSON result, and separate stdout/stderr. Keep
records private. A GitHub workflow, if added, should pin actions by commit,
separate build and offline execution jobs, and transfer only the reviewed executable
and digest manifest. Restrict dispatch to reviewed commits and deny OIDC. A disposable self-hosted VM gives stronger isolation than a reused
runner while costing more setup time. Never register a runner or change
repository settings as part of this check.

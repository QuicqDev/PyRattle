# Trusted Rattle integration

This command runs the committed bridge tests against a digest-approved Rattle
`cat` executable. The build and execution stages are separate. A build job
produces the executable and records its SHA-256. This runner only verifies that
record, copies the executable into a private disposable directory, and runs the
committed `integration/run.py`. It never downloads, compiles, restores a PR
artifact, or publishes anything.

## Acceptance criteria and status

- **Real tests on trusted revisions** are provided by `--trusted-revision`, a
  full commit check, and the required `integration/run.py` entry point. A
  system `cat` is only a harness rehearsal and is not native evidence.
- **Cache and credential isolation** use a cache key derived from the trusted
  revision, fixture digest, and committed suite digest. `--cache-dir` must be
  absolute, owned by the trusted account, and private. The execution environment
  contains only an allowlisted PATH and fresh HOME, temporary, and XDG paths.
  Credentials, proxy variables, Python paths, and build-cache variables are not
  inherited. Never provide a PR-writable cache directory.
- **Resource limits** are applied to the child with CPU, address-space, output
  file, open-file, timeout, and fresh process-session limits. Use an external
  supervisor or cgroup for whole-job memory, disk, descendant cleanup, and
  network enforcement.
- **Machine-readable results** are written with `--result-json`. Results have
  `passed`, `failed`, and `skipped` arrays plus per-stage `build` and
  `execution` values. Required mode turns any skipped or zero-test suite into a
  failure. A skipped check is never reported as passed.

## Rehearse and run

Rehearse with `/usr/bin/cat` or another known local echo executable and its
SHA-256. Label this result as a stand-in. Repeat with a deliberately incorrect
SHA-256 and require `fixture SHA-256 mismatch` before tests start. Discard the
rehearsal cache and state.

From a reviewed checkout, with the independently approved fixture digest:

```sh
/usr/bin/env -i PATH=/usr/bin:/bin LC_ALL=C.UTF-8 \
  /opt/test-venv/bin/python -I -B scripts/trusted_integration.py \
  --trusted-revision "${APPROVED_COMMIT:?}" \
  --cat /opt/fixtures/rattle-cat \
  --cat-sha256 "${APPROVED_CAT_SHA256:?}" \
  --cache-dir /var/cache/pyrattle-trusted \
  --result-json /var/log/pyrattle-trusted/result.json \
  --cpu-seconds 30 --memory-mib 512 --file-mib 16 --timeout 30 \
  --require-network-isolation
```

The final flag refuses to run unless the host can establish a network namespace.
A self-hosted workflow may provide this with a rootless container or a dedicated
unprivileged VM. Hosted runners should not receive publishing credentials,
OIDC, agent sockets, cloud metadata access, or PR-writable caches. If a GitHub
workflow is added, pin every action by commit, run the build job and offline
execution job separately, and pass only the digest manifest between them. A
self-hosted runner reduces setup cost but increases the impact of a sandbox
escape, so use a disposable runner and destroy it after each job.

Capture the commit, wheel and fixture digests, host platform, command, UTC
start/end times, exit status, JSON result, and separate stdout/stderr. Keep
records private. A stand-in pass exercises only the harness and cannot satisfy
native release evidence.

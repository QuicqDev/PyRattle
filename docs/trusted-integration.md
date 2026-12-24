# Trusted Rattle integration

This command runs the committed bridge tests against a digest-approved Rattle
`cat` executable. The build and execution stages are separate. A trusted build
job produces the executable and records its SHA-256. This runner verifies the
approved commit, its own source, and the fixture digest, then executes the
committed `integration/run.py`. It never downloads, compiles, restores a PR
artifact, or publishes anything.

## Acceptance criteria and status

- **Real tests on trusted revisions** are enforced by the full commit check,
  committed suite extraction, fixture digest check, and required test mode. A
  stand-in such as `/usr/bin/cat` exercises only the harness and is not native
  evidence. Native evidence remains pending until a verified compiler artifact
  is supplied.
- **Cache and credential isolation** are enforced by having no persistent cache
  option. Build caches belong to the separate trusted build job and must be
  fresh, private, and unavailable to PR jobs. Forged caches can bypass checks,
  as upstream documents in its [security considerations](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md#security-considerations).
  The execution environment has an allowlisted PATH and fresh private state.
  Credentials, proxy variables, Python paths, and build-cache variables are not
  inherited.
- **Resource limits** are enforced for CPU, address space, output file size,
  open files, wall time, and the complete process group. With
  `--require-network-isolation`, bubblewrap runs the suite in a read-only,
  networkless namespace with an empty temporary filesystem and no capabilities.
  A host supervisor or cgroup must still bound whole-job disk, memory, and
  cleanup after interruption.
- **Machine-readable results** are written with `--result-json`. The result has
  `passed`, `failed`, and `skipped` arrays plus `build` and `execution` stage
  values. The build stage is `not_run` because this command consumes a prebuilt
  artifact. Required mode turns any skip or zero-test suite into a failure.
  A skipped check is never reported as passed.

## Prepare and verify the job

Use an independently reviewed full PyRattle commit and a clean wheel built from
that same commit. Check the runner source and host before launching it. Use an
unprivileged disposable x86-64 Linux host. Keep credentials, agent sockets,
cloud metadata, OIDC, publishing access, and PR-writable storage away from the
job. The runner cannot authenticate the supplied commit, wheel, fixture, or
Rattle proof. Those approvals remain independent operator responsibilities.

Rehearse with a known local echo executable and its SHA-256. Use the same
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
separate build and offline execution jobs, and pass only a reviewed digest
manifest. A disposable self-hosted VM gives stronger isolation than a reused
runner while costing more setup time. Never register a runner or change
repository settings as part of this check.

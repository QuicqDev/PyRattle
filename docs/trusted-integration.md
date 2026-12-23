# Trusted Rattle integration

This opt-in local check runs the [required bridge tests](integration.md)
with a prebuilt Rattle `cat`. Live verification for #14 is pending a
provisioned host and a reviewed executable. No workflow runs this command.

## Prepare a trusted run

- Use a disposable x86-64 Linux host with AVX2, Python 3.10+, Git at
  `/usr/bin/git` and an executable, private-to-the-job `/tmp`. Use an
  unprivileged account. Keep untrusted jobs, shared writable volumes,
  credential files, agent sockets, cloud metadata and publishing access
  (including OIDC) off the host. Disable network access during testing.
- Select an independently reviewed full PyRattle commit. Use a fresh
  checkout of that commit and a clean virtual environment containing the
  verified wheel built from the same commit. Check the runner **before**
  launching it. Never run a script from an unreviewed branch or take the
  approved revision from the checkout under test.
- Obtain the standalone executable for
  [`//tests/programs/cat`](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md)
  from a trusted build of anthropics/rattle at
  `3237c1496bb7566637d2bacf51c67d8c984d4e56`. Require its SHA-256 from
  an independently trusted build record. Keep the build separate and use
  fresh, job-private AnTT and Bazel caches. Disable shared remote caches
  and never restore artifacts or caches from PR jobs. Upstream warns that
  [forged caches can bypass checks](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md#security-considerations).

## Test the sandbox before transferring the fixture

Rehearse the runner below with a known local echo executable such as
`/usr/bin/cat` and its digest. Use the same isolation settings as the real
run. Capture the command, start and end times, exit status and both streams
in a private directory outside the sandbox. Require both bridge tests to
pass. Repeat with a deliberately wrong digest and require the runner's
`fixture SHA-256 mismatch` error before any tests start.

Inside each sandbox, verify a non-root UID, no effective capabilities,
no privilege escalation, only loopback networking, read-only inputs and
an empty executable scratch mount. Confirm build stores and host sockets
are absent. Verify process, time and resource limits from the supervisor.
Fail explicitly on unexpected access. In Bash, a negated command like
`! touch file` alone cannot stop a script under `set -e`. Use an explicit
failure branch and check that denial occurred for the expected reason.
Discard rehearsal state and repeat the controls in the fresh fixture job.

## Run from the checkout root

Set `APPROVED_COMMIT` and `APPROVED_CAT_SHA256` to the lowercase hex
values from the review and build records. Adjust the two absolute paths.

```sh
/usr/bin/env -i PATH=/usr/bin:/bin LC_ALL=C.UTF-8 \
  /opt/test-venv/bin/python -I -B scripts/trusted_integration.py \
  --trusted-revision "${APPROVED_COMMIT:?}" \
  --cat /opt/fixtures/rattle-cat \
  --cat-sha256 "${APPROVED_CAT_SHA256:?}"
```

The runner checks HEAD and its own source, reads the suite from the approved
Git commit and hashes a private copy of the executable before running it.
Each invocation gets a new working directory, home, temporary directory and
XDG paths. Children receive an allowlisted environment and closed stdin.
The runner removes the directory on exit. It never downloads or builds tools.

Require exit status zero and record the commit, wheel and fixture digests,
upstream revision, host platform and text and JSON test results. Missing
inputs, mismatches, timeouts, errors, skips and zero tests fail the check.
Treat output as sensitive. A passing substitute such as system cat exercises
only the harness. The runner cannot authenticate the supplied pins, installed
wheel or Rattle proofs.

Environment filtering provides no filesystem or process sandbox. Enforce
resource and lifetime limits outside the runner and discard the host after
the run, including after interruptions that could leave descendants or files.

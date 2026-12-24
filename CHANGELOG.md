# Changelog

## 0.1.3 (2026-12-24)

- Proof reports now remain `indeterminate` when a build fails without a
  complete, matching Bazel failure event for the requested invocation and
  target. An unproved build that succeeds but has build diagnostics or
  mismatched events used to report `skipped`, and now reports `indeterminate`.
  A `failed` verdict now requires the confirmed Bazel failure shape.
  Contradictory finish events, target completions, test summaries and invalid
  test identities are rejected. Callers that check for `skipped` should also
  handle `indeterminate` and inspect the diagnostics before accepting a result.
  Callers that currently treat `skipped` as the only non-failure outcome should
  also handle `indeterminate` and inspect the diagnostics before accepting a
  result.
- Added transport checks for text, JSON, stderr, binary data and corrupt zlib
  streams, plus broader cat integration coverage. JSON echo and word-count
  examples now document the response types and failure behavior users should
  expect.
- Added isolated trusted-integration execution with per-test outcomes,
  explicit skipped states and safer result handling.
- Documented the installed API and CLI inventory, call signatures, result
  types, error behavior and compatibility details. Updated release-readiness,
  maintainer and installation guidance for this release.
- Hardened the sandbox and CI setup for the integration checks.

PyRattle has not yet been tested with real compiled Rattle programs because the
compiler build has not finished.

## 0.1.2 (2026-12-24)

- Improved `pyrattl doctor` diagnostics with clear tool status and next steps.
- Added a preflight check for the Rattle build mount and documented the Stage 1
  disk-exhaustion failure mode.
- Added a Python error-handling guide and expanded beginner and maintainer
  release documentation.
- Added a working Python-to-Rattle JSON example and its integration fixture.
- Completed the Python-to-Rattle word-count example and documented the
  supported native toolchain requirements.
- Added the 0.1.2 release checklist and updated the release-readiness checks.

See the [0.1.1 to 0.1.2 commit range](https://github.com/QuicqDev/PyRattle/compare/v0.1.1...v0.1.2)
for the complete change history. Native Rattle compiler validation remains
unverified.

## 0.1.1 (2026-12-23)

- Expanded package discovery keywords for the Python bridge, Bazel integration and compiler tooling.

## 0.1.0 (2026-12-23)

- Standalone synchronous `run` and `run_json` retain the 0.0.1 behavior for
  negative deadlines (`subprocess.TimeoutExpired`), booleans and fractions.
  Malformed and nonfinite timeouts are rejected before launch.
- The CLI points to build diagnostics for unconfirmed executables and
  reports missing test results without directing users to empty stderr.
- Text and binary calls reject mixed input types before launch. See the
  [input and timeout rules](docs/execution.md).
- Added `run_bytes` for binary I/O, `Program` for reusable settings and
  `pyrattl.toolchain.discover` for locating tools without automatic execution.
- Added working directory, environment and output limits to bridge calls.
  Exceeding a configured capture limit raises `OutputLimitExceeded`.
- Keep existing text and JSON calls. See the
  [migration examples and rollback steps](docs/compatibility.md).
- Added the `pyrattl` CLI with redacted `doctor`, offline `init` and project
  commands for building, requesting verification and running tests.
  Use `pyrattl --version` to identify the installation. Failure messages
  suggest next steps without printing raw tool output.
- Added cancellable text, bytes and JSON calls in `pyrattl.asyncio_bridge`.
- Added `IncrementalTrials` to compare selected development trials with
  fresh Rattle state and surface discrepancies without a proof verdict.
- Included a starter project and added a searchable offline API reference
  generator keyed by source commit.
- Added `Project` for targeted Bazel builds, native tests, proof reports and
  incremental trials with explicitly configured tools.
- Added opt-in unproved compilation, lossless compiler diagnostics, source
  contract inspection and typed adapters for JSON programs.
- Adopted the MIT license and included it in the wheel and source distribution.
- Added a runnable quickstart, compatibility table, troubleshooting guide,
  contribution and security policies, and issue and pull request templates.

## [0.0.1](https://pypi.org/project/pyrattl/0.0.1/)

- Added `run` for local executables with literal arguments, UTF-8 input,
  captured output, timeouts and optional exit checking.
- Added `run_json` for a single JSON request and response per process.

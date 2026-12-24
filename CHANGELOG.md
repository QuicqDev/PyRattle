# Changelog

## 0.1.2 (release candidate)

- Added a short [beginner path](docs/beginner.md) and a separate
  [maintainer documentation hub](docs/maintainer.md) for release, proof,
  artifact and recovery procedures.
- Added the [0.1.2 release checklist](docs/release-checklist-0.1.2.md), which
  records the exact source, test, artifact, review and publication checks.

## 0.1.1 (unreleased)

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

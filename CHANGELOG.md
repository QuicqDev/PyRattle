# Changelog

## Unreleased

- Negative timeouts now raise `ValueError` before launch. Previously, a
  negative timeout could raise `subprocess.TimeoutExpired`. If you compute
  time left until a deadline, pass `timeout=max(0, remaining)` to request
  an immediate timeout when the deadline has passed.
- Added the `pyrattl` CLI with redacted `doctor`, offline `init` and project
  commands for building, requesting verification and running tests.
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

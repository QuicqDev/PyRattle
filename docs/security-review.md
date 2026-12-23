# Security and reliability review

[Issue #35](https://github.com/QuicqDev/PyRattle/issues/35) covers PyRattle
at `3ff630ce9ef87cae4335a847b8dcaf2e3d91fea9` (pyrattl 0.0.1).
This review traced the installed API, integration runner, tests, packaging
and workflow definitions. The recommendations below are operational controls
or follow-up work. This review changes no runtime or release behavior.

**Use the bridge for trusted, bounded local programs.** The caller must
control which file runs and what it can access. For a service accepting
external inputs, prioritize process and memory limits, then validate data
in both directions. Before release, independently verify the approval and
publisher settings described below.

## Which executable runs

[The bridge](../src/pyrattl/__init__.py) passes an argument list to
`subprocess.run` without requesting a shell. It makes the path absolute
before applying the child's `cwd`, and uses `DEVNULL` for omitted input.
[Execution tests](../tests/test_execution_failures.py) cover literal argument
boundaries. The target can still interpret options. Use a fixed executable
and allowlisted options, pass data on stdin, and avoid shell wrappers.
The child runs with the caller's privileges and inherits the environment by
default. Use a low-privilege account, a controlled directory and a minimal
replacement `env` as described in [execution](execution.md).

Verify executable provenance before use. Keep approved binaries in
directories writable only by trusted maintainers. Apply the same policy
to the [integration runner](../integration/run.py) and to every executable
configured through `Program`. Recheck provenance when deploying updates.

Discovery checks file type and executability. PATH results and Rattle are
never run by discovery. Only explicit AnTT and Bazel paths with
`probe_versions=True` can trigger a five-second `--version` call. That call
inherits the parent environment and captures both streams without a size
limit. The Bazelisk name check cannot identify arbitrary wrappers, and a
version banner cannot authenticate a tool. Leave probing disabled unless
the native executable and its environment are trusted.

## Child lifetime and resource exhaustion

`Program` reuses configuration. [Program tests](../tests/test_program.py)
confirm fresh children. On timeout, `subprocess.run` kills and waits for the
direct child. [Resource tests](../tests/test_resources.py) check repeated
success, failure and timeout paths for reaping on POSIX and descriptor
counts on Linux. They establish no process-tree guarantee.

- The default wait is indefinite. Descendants may survive and hold pipes
  open. Process creation, cleanup and JSON processing can extend total time.
  Set a finite timeout and use an external supervisor for a whole-job
  deadline, descendant cleanup and concurrency limits.
- Both streams accumulate in memory even on failure or with `check=False`.
  A timeout cannot cap bytes. Bound input and producer output, including
  diagnostics. For unpredictable output use a supervisor with memory limits
  and an I/O path that caps both streams during capture. Checking length
  after return is too late. See [resource use](resources.md).

There is no persistent worker, pool, restart policy or request multiplexing.
Before introducing workers, test bounded framing and queues, cancellation,
discarding partial replies after failure, restart limits and shutdown with
in-flight requests. Retrying a timed-out operation may repeat side effects.

## Serialization and diagnostics

[`run_json`](../src/pyrattl/__init__.py) serializes one UTF-8 line with
`allow_nan=False` before launch. It checks exit status before parsing all
stdout as one JSON document. [Protocol tests](../tests/test_json_protocol.py)
cover malformed output, nonzero exit and invalid UTF-8 on stderr, which can
prevent even a valid stdout response from being returned.

Python's default decoder accepts non-finite constants, can overflow a large
exponent to infinity and retains the last occurrence of a repeated object
name. Encoding can also coerce non-string keys to strings. No schema, depth
or application size limits are enforced. Require string keys, validate
types, ranges, finite floats and nesting on both sides, and budget for
simultaneous text and decoded objects. If duplicate names matter, use
`run` and a rejecting `object_pairs_hook` during decoding. The returned
dictionary has already lost that information.

Treat arguments, captured streams and exceptions as sensitive.
`JSONDecodeError.doc` retains the response and process errors may retain
both streams. Log a failure category and status with redacted context.
Use [private reporting](../SECURITY.md) for suspected vulnerabilities.

## External builds and proof claims

PyRattle has no Rattle downloader, compiler driver, build sandbox, artifact
cache or proof verifier. The [integration runner](integration.md) accepts
a prebuilt executable and can skip locally. Use required mode with a
provenanced fixture for integration evidence.

Four files from [anthropics/rattle at the reviewed revision][upstream]
matched the [repository manifest](../tools/external-project.sha256).
Under `rattle/`, `tests/outside/MODULE.bazel` points to a local tree and
`tests/outside/.bazelrc` optionally imports its `user.bazelrc`.
`BUILD.bazel` copies a pre-existing compiler from `build/rattle`.
In `bazel/rules.bzl`, `_binary_impl` publishes an executable for both
proved and unproved paths. Neither the filename nor successful execution
establishes proof status.

Review local configuration, dependencies and compiler provenance. Isolate
even analysis in a disposable workspace with restricted network access,
separate caches and resource limits. As the [external example](external-project.md)
explains, `--nobuild` cannot establish a fresh build. Record the successful
build, revision, options, validation results and output digest together.

## Release infrastructure

- [PR CI](../.github/workflows/ci.yml) uses read-only contents access,
  checkout without persisted credentials and a clean installed-wheel test.
  [CI](../.github/ci-requirements.txt) and [release](../.github/build-requirements.txt)
  tool installs require hashed wheels. Actions are pinned to commit SHAs.
  Both builds use `--no-isolation` in the runner environment. The clean test
  environment isolates installation only. Build code and tests must be
  trusted before release. Review changes to workflows, hashes and
  [backend configuration](../pyproject.toml) together. A separate source
  install can resolve a different Hatchling version under the lower bound.
- [Bot proposals](../.github/workflows/bot-pr.yml) check the proposal SHA
  and single parent against current main and copy the tree without executing
  it. The job can request an app token with contents and PR write access.
  Verify [federation restrictions](bot-pr.md), including dispatcher, workflow,
  event, branch and repository, and deny ruleset bypass. Review the actual
  diff and require CI on the final head regardless of bot attribution.
- [Publishing](../.github/workflows/publish.yml) requires manual dispatch
  on main in the named repository. The read-only build checks project and
  version, tests the wheel built via the sdist and records both SHA-256
  hashes. Publication defaults off. The `publish` job in `pypi` downloads the
  build's artifact by ID without checking out source and requests OIDC
  issuance and attestations. The summary hashes are available for review,
  with no explicit comparison against them in the publish job.
- **Approval depends on external configuration.** Verify protected main,
  required reviews and checks, main-only deployment and the exact PyPI
  Trusted Publisher binding in the [release procedure](release-readiness.md#publication-and-follow-up).
  Only ASH1998 may dispatch for publication after explicit user authorization
  and personally approve `pypi` in GitHub. GitHub permits self-review here.
  Independent Claude Opus review of both live distributions is a mandatory
  manual gate outside the workflow. The reviewer has no deployment authority.
  Withhold approval on failure or drift and repeat review after changes.
  Never automate approval or supply publishing tokens. Compare published
  digests and attestations afterward. Neither the environment name nor
  [CODEOWNERS](../.github/CODEOWNERS) establishes enforcement.

## Verification limits

On Linux with CPython 3.13.5, Ruff formatting and lint, ty, a clean wheel
installation and dependency check, and all 47 installed-wheel unit tests
passed. The suite uses local fixtures and mocks. No real toolchain was
probed, built or run. This review did not exercise hosted workflows, inspect
live access policies or publish artifacts. Reassess when adding build or
worker APIs, changing the wire protocol or changing release authority.

[upstream]: https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle

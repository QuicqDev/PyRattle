# pyrattl release readiness procedure

## 0.1.3 public record

The [0.1.3 release checklist](release-checklist-0.1.3.md) records the checks and publication gates for this release. PyRattle has not yet been tested with real compiled Rattle programs because the compiler build has not finished.


## 0.1.2 public record

The 0.1.2 release is recorded in [release-checklist-0.1.2.md](release-checklist-0.1.2.md). Its reviewed tag is `0225069321fbb3fee0b515dd9544030bfceb003c`, published 2026-12-24.

**Use this procedure before publication.** The [metadata](../pyproject.toml) and
[changelog](../CHANGELOG.md) target `X.Y.Z`. Use the final version number for this release, separate from any numbered rc build.
Record the reviewed main commit and both
artifact hashes in [#17](https://github.com/QuicqDev/PyRattle/issues/17).
Keep the issue open until the post-publication checks pass.

## Draft release notes

PyRattle `X.Y.Z` release notes go here. Describe the user-visible changes and compatibility impact.
The 0.1.0 release adds binary I/O with `run_bytes`, working directory and
environment controls, reusable [Program](program.md) configurations and
[tool discovery](toolchain.md). [Project](project.md) supports targeted
Bazel builds, native tests and incremental trials. The package also adds
the CLI and starter template, asynchronous bridge calls, capture limits,
compiler diagnostics, source contract inspection, typed JSON adapters and
proof reporting. Python 3.10+ is required. The MIT-licensed wheel has no
third-party runtime dependencies.

When upgrading from 0.0.1, keep using `run` and `run_json` for text and
single-document exchanges. As in 0.0.1, [JSON input](json.md) rejects non-finite
floats before launch. Pass text to `run` and bytes to `run_bytes`. Mixed
types raise `TypeError` before launch. Standalone synchronous `run` and
`run_json` still raise `subprocess.TimeoutExpired` for negative deadlines.
See the [migration guide](compatibility.md) for stricter timeout rules on
new APIs. Use [CLI diagnostics](cli.md) to investigate failures without
sharing raw tool output.

Each bridge call launches a fresh process. Supply trusted executables
and workspaces separately. They run with your permissions.
No compiler or proved binary ships in the wheel. Unproved compilation needs
explicit opt-in. A successful build can still yield an indeterminate
[proof report](proof.md) because the pinned toolchain lacks independent
verdict evidence.

## Before approval

Review the [support evidence](support.md), [migration examples](compatibility.md),
[worker experiment](workers.md), [performance findings](performance.md),
[redistribution assessment](redistribution.md) and [recovery drill](recovery.md).
The [compatibility policy](compatibility.md#release-and-support-policy) was
adopted on 2026-12-23. Record other maintainer decisions separately.
Investigate [performance alerts](performance.md#alert-thresholds)
on the final candidate before release.

- [ ] ASH1998 is the sole release lead. No backup is designated. Record
  the [recovery drill](recovery.md) and disposition of blocking reports.
  Only ASH1998 may dispatch for publication and personally approve the
  deployment. The owner adopted this policy on 2026-12-23. Independent
  Claude Opus artifact review is mandatory and grants no deployment rights.
- [ ] Before authorized publication, finalize the candidate and preview
  wording and installation instructions in the README, which PyPI displays
  as the project description. Set the release date in the changelog. Rebuild
  the wheel and sdist from the reviewed changes and recheck both SHA-256
  hashes against the new build summary.
- [ ] Record the final reviewed main SHA and clean checkout status. Match
  `X.Y.Z` in project metadata, changelog and workflow input.
  Check rendered README, examples, license, repository and issue
  links. Reconcile these notes with the final diff and migration risks.
- [ ] Record API, security and packaging reviews, including failure cases,
  proof semantics and executable trust. Review build inputs, dependency hashes,
  action SHA pins and least privilege. Attach green [CI](../.github/workflows/ci.yml)
  run links, platform, test counts and skips for Ubuntu 24.04 Python
  3.10, 3.11, 3.12, 3.13, 3.14 and 3.15. Check which tests actually ran.
- [ ] Obtain [trusted integration](trusted-integration.md) evidence for
  [anthropics/rattle at 3237c1496bb7566637d2bacf51c67d8c984d4e56](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md).
  Record x86-64 Linux AVX2 host details, approved source SHA, wheel and
  `//tests/programs/cat` digests, and required text and JSON outcomes.
  Attach [bootstrap and proof-enabled build evidence](live-validation.md)
  and the word count result. Resolve [zlib interoperability](zlib.md) or
  record explicit milestone-owner deferral and narrow the release claims.
  Stand-ins and skipped runs leave this gate open.

## Inspect the exact distributions

Use a clean reviewed checkout and a fresh directory containing just the
two artifacts from the same [publish workflow](../.github/workflows/publish.yml)
build. The build uses Python 3.12 and hashed build requirements. A local
rehearsal can use `python -m build --no-isolation` with those tools already
installed. From the repository root on Linux, with artifacts in `dist/`.

Before publishing `X.Y.Z`, retain the previous release's artifacts
and hashes recorded in `docs/recovery.md`. The commands below inspect the new
`X.Y.Z` candidate.

```sh
set -eu
version=X.Y.Z
wheel="dist/pyrattl-${version}-py3-none-any.whl"
sdist="dist/pyrattl-${version}.tar.gz"
sha256sum "$wheel" "$sdist"
tar -tzf "$sdist"
python -I scripts/check_release_readiness.py "$wheel"
work=$(mktemp -d)
python -m venv "$work/test"
py="$work/test/bin/python"
"$py" -I -m pip install --no-index --no-deps "$wheel"
"$py" -I -m pip check
"$py" -I -m unittest discover -s tests -v
"$py" -I scripts/check_install.py --checkout
```

Compare both hashes with the build summary. Review the sdist listing and
contents for the expected source, README, MIT LICENSE and build configuration,
and exclude secrets, caches, binaries, installed site dependencies,
generated site output and API snapshots. Run the [quickstart](../README.md#quickstart)
and relevant examples against the installed wheel.

The offline checker reads the wheel without importing it. It requires the
pinned builder's metadata format, URLs, Python floor, no runtime requirements,
pure Python tag, matching README, package sources, typing marker and license,
and complete SHA-256 RECORD entries. When the checkout includes
`src/pyrattl/cli.py`, the checker compares the six files under
`pyrattl/_template` with `templates/starter` and requires the pinned builder's
exact `entry_points.txt` with only `pyrattl = pyrattl.cli:main` under
`[console_scripts]`. Without that module, the wheel must omit
`entry_points.txt`. The checker rejects extra or duplicate files
and limits compressed and expanded sizes to 16 MiB each. Review policy
changes when changing the builder or adding package data. The checker takes
a final or rc version independently of project metadata. It cannot establish
provenance, validate the sdist or confirm live links.

## Publication and follow-up

- [ ] Confirm `X.Y.Z` is unused. Check the effective main rules, required
  reviews and checks, and GitHub **Settings → Environments → pypi**.
  Require main only, ASH1998 as sole reviewer, no admin bypass and the
  ability for ASH1998 to approve their own dispatch. Verify PyPI Trusted
  Publishing for `pyrattl` binds `QuicqDev/PyRattle`, `publish.yml` and
  `pypi`. Only the publish job gets OIDC write access. Never use a personal
  or PyPI API token, automate approval or grant another party deployment access.
- [ ] Obtain separate explicit user authorization for the version and reviewed
  main SHA before dispatch. ASH1998 checks the tip and selects GitHub
  **Actions → Publish pyrattl → Run workflow**, branch **main**, version
  **`X.Y.Z`**, with **Request PyPI publication** checked. Leaving it unchecked
  runs a rehearsal. Each dispatch rebuilds both files.
- [ ] While **publish** waits for **pypi**, verify the run URL, ID, attempt,
  actor, full SHA, version and successful build. Download **distributions**
  from the run summary and match its artifact ID to the build upload.
  Require exactly `pyrattl-${version}-py3-none-any.whl` and `pyrattl-${version}.tar.gz`.
  Compare each SHA-256 to the build summary and reviewed candidate.
  Repeat [distribution checks](#inspect-the-exact-distributions),
  [recovery checks](recovery.md#test-a-release-candidate) and
  [live integration](trusted-integration.md) on those bytes.
- [ ] Give an independent Claude Opus reviewer read-only copies of both
  live files, reviewed source and sanitized evidence without credentials.
  Require independent hash computation, inspection of both archives against
  source and assessment of the validation results. Record the model, UTC,
  findings and explicit pass tied to the run, attempt, SHA, version,
  artifact ID and both file hashes. A rehearsal or summary alone cannot pass.
- [ ] Stop on failure, missing evidence, expiry or drift. Follow
  [recovery](recovery.md). Any change to source, workflow, run, attempt,
  artifact, hashes, controls or evidence requires renewed checks and fresh
  Opus review. Renew authorization if its scope changes.
- [ ] Only after a pass, ASH1998 personally rechecks the pending run and
  evidence, selects **Review deployments → pypi → Approve and deploy**
  in GitHub and records the decision, time and upload result. Preserve the
  run details, distributions, hashes and review privately before the
  three-day artifact expiry.
- [ ] After publication compare both PyPI file hashes and verify attestations
  against the approved workflow and commit. Retain provenance. In a new
  environment install `python -m pip install --no-cache-dir --index-url https://pypi.org/simple pyrattl==${version}`.
  Run `python -m pip check`. Confirm version and import path with
  `python -I scripts/check_install.py --checkout`,
  run the quickstart, check public links and publish final notes with limitations.
- [ ] Triage incorrect proof claims, security, data loss, install failures and
  regressions first. Request redacted reproductions and follow the
  [security policy](../SECURITY.md). Document impact and mitigation, assess
  yanking and ship any fix under a new version with regression coverage.
  Recovery decisions belong to [#36](https://github.com/QuicqDev/PyRattle/issues/36).

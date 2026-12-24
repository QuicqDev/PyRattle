# PyRattle 0.1.2 release checklist

**Status: published 2026-12-24, evidence annotated below.** This record does not grant retrospective approval or speak for ASH1998. Native Rattle compiler validation remains unverified.

## Candidate identity

- [ ] Confirm `project.name == "pyrattl"` and `project.version == "0.1.2"` in
  `pyproject.toml`, and use the same version in `CHANGELOG.md`, the workflow
  input and both artifact filenames.
- [ ] Record the full reviewed `main` SHA, UTC time, repository and a clean
  checkout. Confirm the candidate is a single reviewed commit with no local
  changes.
- [ ] Confirm 0.1.2 has not been uploaded to PyPI. Check the effective branch,
  environment and required-review rules. Do not reuse an uploaded version.

## Required checks on the reviewed checkout

Run these commands from the repository root on Ubuntu 24.04. Save their full
commands, exit status and relevant output with the release record.

```sh
set -eu
test "$(git status --porcelain)" = ""
sha=$(git rev-parse HEAD)
test "$(git rev-parse --verify origin/main)" = "$sha"
python3.12 -I - <<'PY'
import tomllib
from pathlib import Path
p = tomllib.loads(Path("pyproject.toml").read_text())["project"]
assert (p["name"], p["version"]) == ("pyrattl", "0.1.2")
PY
python3.12 -m pip install --only-binary=:all: --require-hashes \
  -r .github/build-requirements.txt
python3.12 -m build --no-isolation
sha256sum dist/pyrattl-0.1.2-py3-none-any.whl dist/pyrattl-0.1.2.tar.gz
python3.12 -I scripts/check_release_readiness.py \
  dist/pyrattl-0.1.2-py3-none-any.whl
python3.12 -I -m unittest discover -s tests -v
```

- [ ] Record both SHA-256 values from the build and compare them with the
  workflow summary. Inspect the sdist listing and wheel `RECORD` entries.
- [ ] Install the wheel in a fresh, offline virtual environment and run
  `pip check`, `python -I scripts/check_install.py --checkout`, the README
  quickstart and the affected documentation examples.
- [ ] Attach green CI links and the actual test counts for every supported
  Python version, recording skips rather than treating them as passes.
- [ ] Review API, security, dependency hashes, action pins, license, README
  links and the documented proof limitations. Confirm no secrets, caches,
  generated site output or unrelated files entered either artifact.
- [ ] Obtain trusted native integration evidence, or record an explicit
  milestone-owner deferral and narrow the release claims. Stand-ins and
  skipped native checks do not close this gate.

## Publication gates

- [ ] ASH1998 independently reviews the exact diff, source SHA, test evidence,
  artifact ID and both hashes. Any source or workflow change requires a fresh
  build and all checks again.
- [ ] Dispatch **Publish pyrattl** from `main` with version `0.1.2` and
  **Request PyPI publication** unchecked for the rehearsal. Record the run URL,
  actor, SHA, attempt and artifact ID.
- [ ] Download the workflow `distributions` artifact and verify it contains
  exactly `pyrattl-0.1.2-py3-none-any.whl` and `pyrattl-0.1.2.tar.gz`. Re-run
  the archive, install, smoke and hash checks on those exact bytes.
- [ ] Obtain the independent read-only artifact review required by the release
  policy. Record reviewer, UTC time, run, attempt, SHA, artifact ID, findings
  and explicit pass.
- [ ] Only after every gate passes, obtain separate explicit authorization and
  have ASH1998 personally approve the protected `pypi` deployment. Never use a
  personal PyPI token or bypass the environment.
- [ ] After publication, compare PyPI hashes and attestations with the approved
  run, perform a clean exact-version install and record the final result.

Any unexplained failure, missing evidence, drift or expired artifact keeps
publication on hold. Follow [release recovery](recovery.md) and retain the
sanitized incident record.


## Evidence annotations for the original gates

The original gates above are retained verbatim. The following annotations correspond to them in order and state what the public record proves.

### Candidate identity

1. **Proved.** `pyproject.toml`, the `v0.1.2` tag, changelog and [publish run](https://github.com/QuicqDev/PyRattle/actions/runs/51522627271) identify `pyrattl` 0.1.2 and both filenames. The run used `0225069321fbb3fee0b515dd9544030bfceb003c`.
2. **Partly proved.** The workflow checkout and tag establish the source and the run time. A separate clean-checkout transcript is not retained.
3. **No longer applicable.** PyPI records publication at 2026-12-24 06:03:26 UTC.

### Required checks on the reviewed checkout

4. **Proved by CI.** The [PR #197 CI run](https://github.com/QuicqDev/PyRattle/actions/runs/51509095903) passed on Python 3.10 through 3.15. Each matrix job ran 267 tests with one skipped test. The publish run also passed its 267-test, one-skip suite.
5. **Partly proved.** The publish artifact [17742401215](https://github.com/QuicqDev/PyRattle/actions/runs/51522627271/artifacts/17742401215) contains exactly the two named files. A post-publication archive listing was checked. The exact wheel installed in a fresh virtual environment on 2026-12-24, and `pip check` passed. The checker from the exported `v0.1.2` tag passed with `Verified pyrattl-0.1.2-py3-none-any.whl SHA256 941ff6b2...`. The README quickstart could not run because no trusted Rattle executable is available.
6. **Partly proved.** CI links and counts are recorded above. The independent API, security, dependency, action-pin and unrelated-file review gates are not evidenced by these runs.
7. **Recorded deferral.** The deployment approval comment records that native Rattle integration was skipped and remains unverified. This is an owner-recorded deferral, not a native pass.

### Publication gates

8. **Partly proved.** PR #195 and PR #197 have ASH1998 approvals. The deployment approval comment records the owner's statement that independent artifact review passed for artifact `17742401215` at `0225069`, with both files matching rehearsal `51510406620`. The reviewer identity and findings are not recorded.
9. **Proved.** Rehearsal [51510406620](https://github.com/QuicqDev/PyRattle/actions/runs/51510406620) skipped publication. [51522627271](https://github.com/QuicqDev/PyRattle/actions/runs/51522627271) published 0.1.2 successfully.
10. **Proved.** The artifact contained exactly the wheel and sdist, and both were rehashed after download.
11. **Proved.** The PyPI `pypi` environment approval API records ASH1998 approval for run 51522627271. The owner's approval comment also records that independent artifact review passed for artifact `17742401215` at `0225069`, and that native integration was skipped and remains unverified. The reviewer identity and findings are not recorded.
12. **Proved present, not independently cryptographically verified here.** PyPI provenance endpoints return one bundle per file, naming `QuicqDev/PyRattle`, `publish.yml` and `pypi`. The published files match the following hashes and sizes.

| File | SHA-256 | Size |
| --- | --- | ---: |
| `pyrattl-0.1.2-py3-none-any.whl` | `941ff6b25b1f8580963cdffea0f6b0057b42e2a29b6fd7455f6a6952c24f55ad` | 46,476 |
| `pyrattl-0.1.2.tar.gz` | `7179a1c8fc949264e179b6c1a3494e92128b1a5e84c5f9cdf823f630ba54cbb1` | 371,683 |

The workflow artifact, GitHub release assets and PyPI files have identical hashes. No mismatch was found.

The release comparison [v0.1.1...v0.1.2](https://github.com/QuicqDev/PyRattle/compare/v0.1.1...v0.1.2) covers the doctor diagnostics, preflight disk check, error guide, JSON and word-count examples, fixture and release documentation.

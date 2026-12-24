# PyRattle 0.1.2 release checklist

**Status: not approved for publication.** This checklist records the evidence
that must exist before PyRattle 0.1.2 is uploaded. Completing a rehearsal does
not publish a release. ASH1998 is the release owner and must give separate,
explicit authorization for the final version and reviewed `main` commit.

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

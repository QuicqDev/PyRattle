# PyRattle 0.1.3 release checklist

**Status: release record prepared for publication on 2026-12-24.** PyRattle has not been tested against real compiled Rattle programs because the compiler build has not finished. Stand-ins and skipped native checks are not native evidence.

## Candidate identity

- [ ] Confirm `project.name == "pyrattl"` and `project.version == "0.1.3"` in `pyproject.toml`, with the same version in the changelog, workflow input and both artifact filenames.
- [ ] Confirm the README PyPI badge URL and alt text carry the same `project.version`.
- [ ] Record the reviewed `main` SHA, UTC time, repository and clean checkout. Confirm this release preparation is one reviewed commit.
- [ ] Confirm 0.1.3 is unused on PyPI and check the effective branch, environment and required-review rules.

## Required checks on the reviewed checkout

Run from the repository root and retain commands, exit statuses, test counts and relevant output.

```sh
set -eu
python3.12 -I - <<'PY'
import tomllib
from pathlib import Path
p = tomllib.loads(Path("pyproject.toml").read_text())["project"]
assert (p["name"], p["version"]) == ("pyrattl", "0.1.3")
PY
python3.12 -m build --no-isolation
sha256sum dist/pyrattl-0.1.3-py3-none-any.whl dist/pyrattl-0.1.3.tar.gz
python3.12 -I scripts/check_release_readiness.py dist/pyrattl-0.1.3-py3-none-any.whl
python3.12 -I -m unittest discover -s tests -v
```

- [ ] Inspect the sdist listing and wheel `RECORD` entries. Install the exact wheel in a fresh offline environment, run `pip check`, `scripts/check_install.py --checkout`, and documentation examples.
- [ ] Build the documentation site and record its result. Deploy the website version and `llms.txt` install instructions after 0.1.3 has been published to PyPI. Until then, visitors must not be sent to an install command that cannot resolve.
- [ ] Review API, security, dependency hashes, action pins, license, links and proof limitations. Confirm no generated site output or unrelated files entered either artifact.
- [ ] Obtain trusted native integration evidence, or record an explicit milestone-owner deferral. The compiler build is unfinished, so this candidate has no real compiled-Rattle test evidence.

## Publication gates

- [ ] Obtain independent review of the exact diff, source SHA, test evidence, artifact ID and both hashes.
- [ ] Dispatch the protected publish workflow from `main` with version `0.1.3`; keep publication authorization with the designated release maintainer.
- [ ] Verify the workflow artifact contains exactly `pyrattl-0.1.3-py3-none-any.whl` and `pyrattl-0.1.3.tar.gz`, and re-run archive, install, smoke and hash checks on those bytes.
- [ ] After publication, deploy the website and `llms.txt` changes, compare PyPI hashes and attestations with the approved run, and perform a clean exact-version install.

Any unexplained failure, missing evidence, drift or expired artifact keeps publication on hold. Follow [release recovery](recovery.md).

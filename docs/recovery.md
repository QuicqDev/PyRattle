# Release recovery and maintainer handoff

This proposed handoff procedure awaits maintainer confirmation. The drill
below used one operator and did not appoint a release lead or backup.

**Hold publication on any unexplained failure.** The release lead owns the
decision until a named backup acknowledges the handoff. Keep an incident
record with UTC timestamps. Use the [private channel](../SECURITY.md) for
suspected vulnerabilities or compromised artifacts. Keep secrets, raw logs
and sensitive inputs out of public reports.

## Test a release candidate

1. The lead selects a reviewed commit on main with a unique PEP 440 version
   such as `1.0.0rc1` in project metadata. Check the changelog, migration
   notes, licenses, package contents, dependencies, supported Python matrix
   and actual CI and integration results against the
   [release checklist](https://github.com/QuicqDev/PyRattle/issues/17).
   Record skipped checks and known limitations.
2. For an authorized candidate build, use [Publish pyrattl](../.github/workflows/publish.yml)
   on main with that exact version and **publish unchecked**. Confirm the
   run SHA and successful build and tests. Save the run URL, artifact ID,
   both summary SHA-256 values and provenance before the three-day artifact
   expiry. Share the reviewed checkout, unpacked `distributions` artifact
   and independently authenticated summary with testers.
3. From that checkout, use Python 3.10+ with venv and bundled pip. Set
   `dist` to the directory containing both files, `version` to the exact
   candidate, and `wheel` and `sdist` to the respective lowercase SHA-256
   values from the run summary. Only test trusted code in a disposable
   environment without credentials. A matching hash alone cannot establish
   who built it.

   ```sh
   python -I scripts/rehearse_recovery.py "$dist" "$version" "$wheel" "$sdist"
   ```

   Expect both hashes to match, a fresh local wheel installation, a clean
   pip dependency check, the exact installed version and successful
   [checkout smoke tests](../scripts/check_install.py). The script only
   hashes the source archive. The build workflow builds the wheel from it.
   Run the [quickstart](../README.md#quickstart) and affected application
   scenarios separately. Record OS, Python, upstream revision, expected
   and observed results and minimal sanitized steps in a
   [report](https://github.com/QuicqDev/PyRattle/issues) for nonsecurity bugs.
4. Assign each report an owner and impact. Block on incorrect proof claims,
   security or integrity concerns, data loss, broken supported installations
   and serious regressions. Record affected versions, mitigation, reproducer,
   fix commit and regression test. Have the backup repeat the failing case
   on a fresh candidate and link passing evidence before clearing the report.
   Document deferrals and rationale for lesser issues. Keep the hold while
   any blocker remains open. A final version needs its own checks and
   independent approval because a new workflow run rebuilds the artifacts.

## Respond to a failure

- **Before upload**, withhold approval. Preserve the failing step, expected
  and actual hashes, run and artifact IDs and sanitized evidence. Quarantine
  suspect copies. Investigate the source, build inputs and transfer path.
  Recover verified originals for a confirmed copy error. For a build defect,
  review the fix and repeat the candidate checks. Never adopt a failing
  file's hash as the new reference.
- **After a partial, uncertain or completed upload**, check PyPI's actual
  file inventory, hashes and attestations against the run before any retry.
  Treat any uploaded version as consumed. Warn affected users with the
  affected range, symptoms and a verified safe pin or feature workaround.
  Exact pins may still install yanked files. Have authorized maintainers
  assess a yank and record the decision and reason. Escalate suspected
  compromise privately and suspend further releases pending investigation.
- **Resume** only after independent review of the evidence and
  [publisher controls](security-review.md), including environment approvals,
  branch restrictions and trusted publisher binding. Use the protected
  workflow for a corrected, unused version. Verify the published digests,
  attestations, clean exact-version install, quickstart and original failing
  case. Update the advisory or release notes, notify reporters and record
  follow-up owners and dates.

## Practice the handoff offline

Use a trusted checkout and already installed [build tools](../.github/build-requirements.txt).
For a local drill only, the outgoing maintainer creates the baseline below
from the repository root in a POSIX shell. Use the checkout's actual version.
Do not use locally computed hashes to authenticate downloaded candidates.

```sh
git rev-parse HEAD
git status --short
version=0.0.1
dist=$(mktemp -d)
python -m build --no-isolation --outdir "$dist"
sha256sum "$dist/pyrattl-$version-py3-none-any.whl" "$dist/pyrattl-$version.tar.gz"
```

Record the two hashes as `wheel` and `sdist` in that order. Set those shell
variables and inject damage into a temporary wheel copy.

```sh
python -I scripts/rehearse_recovery.py "$dist" "$version" "$wheel" "$sdist" --damage-wheel
```

Expect exit 1 and **HOLD** naming the wheel before installation. Any other
failure needs investigation. Pass the following record to the backup via a
trusted channel. Never transfer credentials.

| Outgoing lead records | Incoming maintainer confirms |
| --- | --- |
| Lead, backup, UTC time, incident and next update | Acknowledgement, ownership and next action |
| Commit, version, run or local build, artifact location, both hashes | Independent source and artifact checks |
| Failure, exposure, mitigation, open reports and test evidence | Reproduction, disposition and remaining holds |
| Approval state, required reviewers and escalation contact | Own access and independent reviewer availability |

The backup repeats the undamaged candidate command above in a fresh process
using the recorded values and original files. Confirm the failed copy was
isolated and the original hashes are unchanged. Record the result and read
back the release decision. If access or evidence is missing, escalate to
the repository owners and keep the hold.

### Drill record, 2026-12-22 UTC

One operator simulated both roles on Linux x86-64, Python 3.13.2, at
`d1f147375f307a00e01d564eb4c4ea13059c56a5`. The local offline build used
the release build requirements and produced these **drill-only** hashes.

| Local file | SHA-256 |
| --- | --- |
| `pyrattl-0.0.1-py3-none-any.whl` | `971860ad09dd2922f5cdd45703dfb39fb071ccc6b9a33c187ad57c29c8c0e76b` |
| `pyrattl-0.0.1.tar.gz` | `daff094dee9cb7e7d94bcbeed1d02249f5e2fb8bf781afc8383c94458eadf7f3` |

The lead observed HOLD and exit 1 for the damaged wheel and separately
for an incorrect sdist reference hash. The backup role rechecked the
unchanged originals and passed the clean installation and smoke checks.
All 169 installed-wheel unit tests passed separately. This resolved the
simulated copy incident only. **Release remains on hold.** The checkout
[shares its version](installation.md) with an existing distribution.
No Rattle build or proof was run at the [upstream pin](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md).
Independent human handoff, live access checks, candidate announcement,
real report disposition and publication remain outside this drill.

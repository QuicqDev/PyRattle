# Release recovery

**ASH1998 is the sole release lead.** No backup is required. If the lead
is unavailable, leave publication on hold until the lead resumes. Only ASH1998
may publish. Follow the [release procedure](release-readiness.md#publication-and-follow-up)
for explicit user authorization, independent Claude Opus review of the live
wheel and sdist, then ASH1998's personal GitHub environment approval.

**Hold publication on any unexplained failure.** Use the
[private channel](../SECURITY.md) for suspected vulnerabilities or
compromised artifacts. Keep secrets, raw logs and sensitive inputs out
of public reports.

## Pause and resume

Before stopping, write a dated HOLD entry in a durable, access-controlled
incident record outside the checkout and temporary build directories.
Keep the evidence available beyond workflow artifact expiry. Record

- UTC time, lead, incident ID, affected users or versions and next update
- full source SHA, version, build origin, run URL, artifact ID, storage
  location, filenames, trusted SHA-256 values and their source
- failed step and exit status, observed hashes, sanitized logs, containment,
  open reports and links to completed checks
- upload and approval state, unresolved blockers and the next safe action.

On restart, read the last entry in a fresh session. Confirm access, the
clean checkout SHA, artifact provenance and both digests against the
original record. Check the workflow and PyPI for any change in upload
state. If evidence is missing or inconsistent, keep the hold and investigate.
Repeat the failed check and clean install below. Append UTC results and
remaining decisions without overwriting the failure. Clearing a copy
incident only allows candidate testing to continue.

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
   fix commit and regression test. ASH1998 repeats the failing
   case on a fresh candidate and links passing evidence before clearing
   the report.
   Document deferrals and rationale for lesser issues. Keep the hold while
   any blocker remains open. A final version needs its own checks and
   fresh Claude Opus review because a new workflow run rebuilds the artifacts.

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
  Exact pins may still install yanked files. Have ASH1998 assess
  a yank and record the decision and reason. Escalate suspected
  compromise privately and suspend further releases pending investigation.
- **Resume publication** only after rechecking the evidence and
  [publisher controls](security-review.md), including environment approvals,
  branch restrictions and trusted publisher binding. Use the protected
  workflow for a corrected, unused version. Obtain separate explicit user
  authorization before dispatch. Repeat Claude Opus review on the new
  run and after any change. Keep publication on hold until it passes and
  ASH1998 personally approves `pypi` in GitHub. Verify the published digests,
  attestations, clean exact-version install, quickstart and original failing
  case. Update the advisory or release notes, notify reporters and record
  follow-up owners and dates.

## Rehearse recovery offline

Use copies of an existing trusted candidate in a private drill directory.
Check both against the saved build digests before starting. Record the
checkout path and full SHA, absolute copy directory, version and both
expected digests as described above. Use the same variables as in the
candidate test. From the clean candidate checkout run

```sh
python -I scripts/rehearse_recovery.py "$dist" "$version" "$wheel" "$sdist" --damage-wheel
```

Expect exit 1 and **HOLD** naming the wheel before installation. The script
damages only its temporary copy and removes it on exit. Save the failure
and next action, then close the shell. In a new shell restore the paths,
version and hashes from the written record. Check the original files and
copies again. Run the candidate command without `--damage-wheel` and
record the exit status and smoke results. Investigate any other outcome.

### Local drill on 2026-12-23 UTC

The published 0.1.0 artifacts were produced by [publish run 51374536144](https://github.com/QuicqDev/PyRattle/actions/runs/51374536144) from reviewed commit `96e45aeb0eafa50bd66fa9c89391fec7b8a989d5`. The PyPI records and run artifact hashes are authoritative.

| Local file | SHA-256 |
| --- | --- |
| `pyrattl-0.1.0-py3-none-any.whl` | `19e50e05ecefd624c28fb0d76e27c0ae1151b91ed531ef14070c78324d89522f` |
| `pyrattl-0.1.0.tar.gz` | `609b027eda18119d15e8f0eab5d220a15e540881c46d304eaa9033cc49c3b40c` |

- At 10:55:36 the sdist passed. The damaged wheel produced
  `7a0a379616e4b34236464be2a779de8f2c60f3bc6679cdbb3674a72a6c6394d3`.
  HOLD blocked installation with exit 1. The operator saved the incident,
  checkout, version, digest manifest and failure output, then ended the session.
- In a fresh shell the operator read the saved state, confirmed the clean
  checkout and reverified both originals and copies. By 10:55:58 a fresh
  offline virtual environment passed the wheel install, exact version,
  `pip check`, text, JSON, Program, binary and local file lookup checks
  with exit 0.

Only the simulated copy failure was resolved. **Publication remains on
hold.** No independent handoff, live integration, real report resolution,
publication approval or upload occurred in this drill.

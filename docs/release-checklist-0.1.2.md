# PyRattle 0.1.2 release evidence

**Status: published, with evidence recorded below.** This record documents what
can be established after publication. It does not approve the release or speak
for ASH1998. Native Rattle compiler validation remains unverified.

## Candidate identity

- [x] The package metadata and reviewed tag identify `pyrattl` version `0.1.2`.
  The [v0.1.2 tag](https://github.com/QuicqDev/PyRattle/releases/tag/v0.1.2)
  points to `0225069321fbb3fee0b515dd9544030bfceb003c`, and the
  [publication run](https://github.com/QuicqDev/PyRattle/actions/runs/51522627271)
  used that SHA and built both `pyrattl-0.1.2-py3-none-any.whl` and
  `pyrattl-0.1.2.tar.gz`.
- [x] GitHub records the tag release at 2026-12-24 06:10:37 UTC. The workflow
  was dispatched by ASH1998 at 06:00:40 UTC and completed successfully.
  The workflow checkout and successful build establish the source used by the
  run. A separate clean-checkout record is not available here.
- [ ] The pre-publication “unused version” gate is no longer applicable.
  PyPI records 0.1.2 as published at 2026-12-24 06:03:26 UTC.

## Required checks on the reviewed checkout

- [x] The publish build completed successfully and ran 267 unit tests with one
  skipped test. See the [workflow run](https://github.com/QuicqDev/PyRattle/actions/runs/51522627271).
- [x] The `distributions` artifact was uploaded by that run as artifact
  [17742401215](https://github.com/QuicqDev/PyRattle/actions/runs/51522627271/artifacts/17742401215).
  Downloading it produced exactly the wheel and sdist named above.
- [ ] An offline fresh-environment install, `pip check`, README quickstart and
  affected-example run are not evidenced by the publish record.
- [ ] Supported-version CI counts, API/security/dependency review and a clean
  artifact-content review are not evidenced in this record.
- [ ] Trusted native integration evidence is not available. Stand-ins and
  skipped native checks do not close this gate.

## Publication gates

- [ ] The [PR #195 review](https://github.com/QuicqDev/PyRattle/pull/195) and
  [PR #197 review](https://github.com/QuicqDev/PyRattle/pull/197) show approvals
  for the release metadata and readiness checker. They do not evidence an
  independent review of the exact published bytes, authorization, or deployment
  approval, so those gates remain unevidenced.
- [x] A rehearsal run [51510406620](https://github.com/QuicqDev/PyRattle/actions/runs/51510406620)
  completed with publication skipped. The publication run
  [51522627271](https://github.com/QuicqDev/PyRattle/actions/runs/51522627271)
  completed successfully for version 0.1.2.
- [x] The workflow artifact contained exactly two files. The artifact download,
  GitHub release assets and PyPI files have identical SHA-256 values:

  | File | SHA-256 | Size |
  | --- | --- | ---: |
  | `pyrattl-0.1.2-py3-none-any.whl` | `941ff6b25b1f8580963cdffea0f6b0057b42e2a29b6fd7455f6a6952c24f55ad` | 46,476 |
  | `pyrattl-0.1.2.tar.gz` | `7179a1c8fc949264e179b6c1a3494e92128b1a5e84c5f9cdf823f630ba54cbb1` | 371,683 |

  The [GitHub release assets](https://github.com/QuicqDev/PyRattle/releases/tag/v0.1.2)
  and [PyPI file records](https://pypi.org/project/pyrattl/0.1.2/) report the
  same hashes and sizes. No mismatch was found.
- [ ] The publish log records that PyPI attestations were generated for both
  files, including the hashes above. An independent GitHub attestation lookup
  returned no record, so attestation verification is **not evidenced** here.
- [ ] A separate read-only artifact review, explicit release authorization and
  protected-environment approval are not evidenced. This record does not infer
  any of them from the successful workflow.
- [x] PyPI publication is independently visible at
  [pyrattl 0.1.2](https://pypi.org/project/pyrattl/), uploaded at
  2026-12-24 06:03:26 UTC. The post-publication hash comparison passed.

## Scope of the 0.1.2 change

The [v0.1.1...v0.1.2 comparison](https://github.com/QuicqDev/PyRattle/compare/v0.1.1...v0.1.2)
contains the doctor diagnostics, build-mount preflight, error guide, JSON
example, pinned `cat` fixture, word-count example, beginner and maintainer
documentation, and release-check updates recorded in the changelog.

Any missing evidence, native-validation failure or future source drift still
requires the recovery procedure in [recovery.md](recovery.md). Do not treat
this evidence record as retrospective approval.

# pyrattl 0.1.2 release audit

**Published 2026-12-24.** This page records the public release facts and the
remaining evidence limits. It does not grant approval or replace the release
owner’s authorization. See the detailed [0.1.2 evidence checklist](release-checklist-0.1.2.md).

## Release identity

- Reviewed tag: [`v0.1.2`](https://github.com/QuicqDev/PyRattle/releases/tag/v0.1.2)
- Source SHA: `0225069321fbb3fee0b515dd9544030bfceb003c`
- GitHub release published: 2026-12-24 06:10:37 UTC
- PyPI upload: 2026-12-24 06:03:26 UTC
- Publish workflow: [run 51522627271](https://github.com/QuicqDev/PyRattle/actions/runs/51522627271)
- Native Rattle compiler validation: **unverified**

## What shipped

PyRattle 0.1.2 improves `pyrattl doctor` status and next-step diagnostics,
checks the Rattle build mount before bootstrap, and documents the Stage 1 disk
failure. It adds a Python error-handling guide, beginner and maintainer release
documentation, a working Python-to-Rattle JSON example with its pinned `cat`
fixture, and a completed Python-to-Rattle word-count example. The release also
updates the release-readiness checks and supported native toolchain guidance.
See the [v0.1.1 to v0.1.2 comparison](https://github.com/QuicqDev/PyRattle/compare/v0.1.1...v0.1.2).

## Published files

The workflow artifact, GitHub release assets and PyPI files match byte-for-byte
by SHA-256. The wheel hash is
`941ff6b25b1f8580963cdffea0f6b0057b42e2a29b6fd7455f6a6952c24f55ad` and the
sdist hash is
`7179a1c8fc949264e179b6c1a3494e92128b1a5e84c5f9cdf823f630ba54cbb1`.
The workflow log records PyPI attestations generated for both files. Independent
attestation verification and an independent artifact review are not evidenced.

The workflow reports 267 tests with one skip. It does not establish a fresh
offline install, every supported-version count, or trusted native integration.
Those limitations remain part of the release record.

## Inspect the exact distributions

Use the [published artifact evidence](release-checklist-0.1.2.md#publication-gates)
to inspect the exact wheel and sdist. Their SHA-256 values match across the
workflow artifact, GitHub release and PyPI. A fresh offline install and
quickstart run are not evidenced in the publication record.

## Publication and follow-up

Publication is recorded in the [0.1.2 checklist](release-checklist-0.1.2.md).
The workflow generated PyPI attestations and the files match by hash.
Independent attestation verification, artifact review, trusted native
integration and any deployment authorization remain unevidenced.

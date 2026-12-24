# Maintainer documentation

These guides describe repository controls, evidence and release operations.
They are intended for maintainers and release reviewers. A beginner starting
with PyRattle should use the [beginner path](beginner.md) instead.

## Release 0.1.3

Use the [0.1.3 release checklist](release-checklist-0.1.3.md) for the reviewed source revision, checks, artifact hashes and approvals.

## Release 0.1.2

Use the [0.1.2 release checklist](release-checklist-0.1.2.md) to record the
exact source revision, checks, artifact hashes and approvals before
publication. The broader [release readiness audit](release-readiness.md)
contains the standing policy and detailed distribution inspection commands.

## Evidence and controls

- [Build artifacts](artifacts.md) explains ownership and digest evidence.
- [Proof evidence](proof.md) explains what a build can and cannot establish.
- [Trusted integration](trusted-integration.md) and [live validation](live-validation.md)
  record native-toolchain evidence.
- [Security review](security-review.md) covers permissions, provenance and
  trusted publishing.
- [Release recovery](recovery.md) describes holds, failed checks and resume
  criteria.
- [Bot pull requests](bot-pr.md) documents bot-authored submission and review.

Do not publish from a local rehearsal. Publication requires the protected
workflow, the recorded checks and the authorized human approval described in
the checklist.

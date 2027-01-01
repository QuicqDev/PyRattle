# Proof trust boundary

Issue #289 closes the circular-validation case. A successful command and a
caller-supplied mode are observations. Neither one authorizes `verified`.
`proof_report` can return that verdict only after an independently reviewed
Action v1 chain binds the configured target to the checked producer, the
complete execution index, the publication bytes and the installed file.

Verification requires matching build events, including for direct calls to
`proof_report`. The verdict covers the reviewed chain. It does not establish
the absence of assumptions. The reviewed guarantee remains available in
`corroboration_scope` even when bound evidence limits `scope` to
`conditional-mir`. A disagreement produces a diagnostic. A published sidecar
without independent binary output metadata is checked for byte identity only.
The report warns that its assumptions were not inspected and sets `scope`
to `unknown`. Inspection also leaves scope unknown for empty, logic-only
or unrecognized text. Reject unknown scope and review the diagnostics and
assumptions before accepting a verified result.

The trust regression suite keeps one positive control and mutates one trust
input at a time. It changes `actual_mode`, `action.inputs["digest"]`, the bytes
of a declared `*.verdict.axioms` sidecar and the Action identity. Every mutation
returns
`indeterminate`. The positive control remains `verified`, which detects an
overly strict gate that rejects a complete chain as well as a weak gate that
accepts forged evidence.

The caller has no authority to promote a report. Passing
`actual_mode="proved"`, changing command output, or setting a successful exit
code without a corroboration record leaves the result `indeterminate`. Only
authenticated, reviewed `ExecutionIndex` records that match the Action and its
installed outputs can promote a report. A fabricated index type is rejected,
and the review flag cannot repair an identity, digest, publication or
execution-index mismatch.

The review regressions also reject malformed build events, incompatible modes,
non-boolean review flags, fabricated indexes, conflicting digests and replayed
invocations. A warm hit must agree with the complete execution index for both
the current and original runs. These controls use synthetic fixtures.

The test records only verdicts and mutation names. It excludes workspace paths,
command output, executable bytes and any build-service credentials. See
[`evidence/C8.json`](../evidence/C8.json) for the sanitized run summary.

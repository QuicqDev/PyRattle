import unittest
from dataclasses import replace
from pathlib import Path

from pyrattl.explain_catalog import hint
from pyrattl.explain_proof import verdict_hint
from pyrattl.project import CommandResult
from pyrattl.proof import proof_report


class VerdictHintTests(unittest.TestCase):
    def setUp(self) -> None:
        self.command = CommandResult(
            ("bazel", "build", "//:app"), Path("."), 0, b"verified", b""
        )
        self.report = proof_report(
            command=self.command,
            target="//:app",
            invocation="one",
            actual_mode="proved",
        )

    def test_zero_exit_unknown(self) -> None:
        self.assertEqual(self.report.verdict, "indeterminate")
        self.assertEqual(verdict_hint(self.report), hint("proof.unresolved"))
        unknown = proof_report(command=self.command, target="//:app", invocation="one")
        guidance = verdict_hint(unknown)
        self.assertEqual(guidance.id, "proof.mode_unknown")
        self.assertIn("actual mode", guidance.next_step)
        self.assertEqual(unknown.verdict, "indeterminate")

    def test_skipped_with_or_without_observed_mode(self) -> None:
        skipped = proof_report(
            command=self.command,
            target="//:app",
            invocation="one",
            requested_mode="unproved",
            actual_mode="unproved",
            allow_unproved=True,
        )
        self.assertEqual(verdict_hint(skipped), hint("proof.skipped"))
        self.assertEqual(
            verdict_hint(replace(skipped, actual_mode=None)), hint("proof.skipped")
        )
        self.assertEqual(
            verdict_hint(replace(skipped, verdict="verified")).id, "proof.review"
        )

    def test_failed_target_needs_diagnosis_even_without_mode(self) -> None:
        failed = replace(
            self.report,
            command=replace(self.command, returncode=1),
            verdict="failed",
            actual_mode=None,
            diagnostics=(),
        )
        guidance = verdict_hint(failed)
        self.assertEqual(guidance.id, "proof.failed")
        self.assertIn("compiler error", guidance.next_step)
        self.assertIn("rejected proof", guidance.next_step)

    def test_interruption_does_not_establish_failure(self) -> None:
        interrupted = proof_report(
            command=replace(self.command, returncode=8),
            target="//:app",
            invocation="one",
            actual_mode="proved",
        )
        self.assertEqual(interrupted.verdict, "indeterminate")
        self.assertEqual(verdict_hint(interrupted).id, "proof.incomplete")

    def test_verified_is_attributed_to_the_report(self) -> None:
        verified = replace(self.report, verdict="verified", diagnostics=())
        guidance = verdict_hint(verified)
        self.assertEqual(guidance.id, "proof.verified")
        self.assertIn("scope", guidance.next_step)

    def test_contradictions_require_review(self) -> None:
        for report in (
            replace(self.report, actual_mode="unproved", verdict="skipped"),
            replace(self.report, requested_mode="unproved", allow_unproved=True),
            replace(self.report, verdict="skipped"),
            replace(self.report, verdict="failed"),
            replace(self.report, verdict="verified"),
            replace(self.report, verdict="verified", actual_mode=None, diagnostics=()),
            replace(
                self.report,
                verdict="verified",
                command=replace(self.command, returncode=1),
            ),
            replace(
                self.report, diagnostics=("Proof event mismatch: private details",)
            ),
        ):
            with self.subTest(report=report):
                before = report.verdict
                guidance = verdict_hint(report)
                self.assertEqual(guidance.id, "proof.review")
                self.assertIn("review", guidance.summary)
                self.assertNotIn("private", repr(guidance))
                self.assertEqual(report.verdict, before)

import unittest
from dataclasses import replace

from test_proof import CorroboratedProofTests


class ProofTrustMutationTests(CorroboratedProofTests):
    """The reviewed chain must remain the source of every positive claim."""

    def test_independent_positive_control_is_verified(self) -> None:
        report = self.report()
        self.assertEqual(report.verdict, "verified")
        self.assertTrue(report.corroborated)
        self.assertEqual(report.scope, "main-mir")

    def test_reported_mode_mutation_stays_indeterminate(self) -> None:
        report = self.report()
        # The command's caller cannot turn a proved chain into a different mode.
        from pyrattl.proof import proof_report

        mutated = proof_report(
            command=report.command,
            target=report.target,
            invocation=report.invocation,
            outputs=report.outputs,
            actual_mode="unproved",
            corroboration=self.chain,
        )
        self.assertEqual(report.verdict, "verified")
        self.assertEqual(mutated.verdict, "indeterminate")
        self.assertFalse(mutated.corroborated)

    def test_source_digest_mutation_stays_indeterminate(self) -> None:
        forged = replace(
            self.action,
            sha256={self.app_name: "0" * 64},
            publication={
                **self.action.publication,
                "input_sha256": "0" * 64,
            },
        )
        report = self.report(replace(self.chain, action=forged))
        self.assertEqual(report.verdict, "indeterminate")
        self.assertFalse(report.corroborated)

    def test_sidecar_mutation_stays_indeterminate(self) -> None:
        sidecar = self.root / "app.verdict.axioms"
        sidecar.write_bytes(b"forged sidecar")
        report = self.report(
            replace(
                self.chain,
                installed={self.app_name: self.app, "sidecar": sidecar},
            )
        )
        self.assertEqual(report.verdict, "indeterminate")
        self.assertFalse(report.corroborated)

    def test_action_identity_mutation_stays_indeterminate(self) -> None:
        forged = replace(self.action, invocation="other")
        report = self.report(replace(self.chain, action=forged))
        self.assertEqual(report.verdict, "indeterminate")
        self.assertFalse(report.corroborated)

    def test_caller_mode_has_no_authority_without_chain(self) -> None:
        from pyrattl.project import CommandResult
        from pyrattl.proof import proof_report

        report = proof_report(
            command=CommandResult(
                ("bazel", "build", self.target), self.root, 0, b"", b""
            ),
            target=self.target,
            invocation=self.invocation,
            outputs=(self.app,),
            actual_mode="proved",
        )
        self.assertEqual(report.verdict, "indeterminate")
        self.assertFalse(report.corroborated)


if __name__ == "__main__":
    unittest.main()

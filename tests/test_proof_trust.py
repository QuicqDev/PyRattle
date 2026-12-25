import unittest
from dataclasses import replace
from hashlib import sha256

from test_proof import CorroboratedProofTests

from pyrattl._execution_index import Execution, ExecutionIndex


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
            inputs={**self.action.inputs, "digest": "0" * 64},
        )
        report = self.report(replace(self.chain, action=forged))
        self.assertEqual(report.verdict, "indeterminate")
        self.assertFalse(report.corroborated)

    def test_sidecar_mutation_stays_indeterminate(self) -> None:
        sidecar_name = self.app_name + ".verdict.axioms"
        sidecar = self.root / "app.verdict.axioms"
        sidecar_data = b"declared sidecar\n"
        sidecar.write_bytes(sidecar_data)
        sidecar_digest = sha256(sidecar_data).hexdigest()
        declared = replace(
            self.action,
            publication={
                **self.action.publication,
                "outputs": [self.app_name, sidecar_name],
                "lengths": {
                    self.app_name: len(self.data),
                    sidecar_name: len(sidecar_data),
                },
            },
            sha256={
                self.app_name: self.action.sha256[self.app_name],
                sidecar_name: sidecar_digest,
            },
        )
        declared_done = replace(
            declared,
            validation={**declared.validation, "events": "complete", "result": "proved"},
        )
        declared_index = ExecutionIndex(
            trusted_records=[Execution(declared_done, 0, False)], complete=True
        )
        declared_chain = replace(
            self.chain,
            action=declared,
            actions=(replace(self.check, outputs=(self.source, sidecar_name)), self.copy),
            execution_index=declared_index,
            installed={self.app_name: self.app, sidecar_name: sidecar},
        )
        from pyrattl.proof import proof_report

        def reviewed_report():
            return proof_report(
                command=self.report(declared_chain).command,
                target=self.target,
                invocation=self.invocation,
                outputs=(self.app, sidecar),
                actual_mode="proved",
                corroboration=declared_chain,
            )

        self.assertEqual(reviewed_report().verdict, "verified")

        sidecar.write_bytes(b"forged sidecar\n")
        report = reviewed_report()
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

import json
import unittest
from dataclasses import replace
from hashlib import sha256

from test_chain import execution
from test_proof import FOREIGN, CorroboratedProofTests

from pyrattl._execution_index import ExecutionIndex
from pyrattl.explain_binding import binding_hints
from pyrattl.explain_cli import _projection
from pyrattl.explain_proof import verdict_hint
from pyrattl.proof import BinaryOutputs, Build, proof_report


class ProofTrustMutationTests(CorroboratedProofTests):
    """The reviewed chain must remain the source of every positive claim."""

    def test_independent_positive_control_is_verified(self) -> None:
        report = self.report()
        self.assertEqual(report.verdict, "verified")
        self.assertTrue(report.corroborated)
        self.assertEqual(report.scope, "main-mir")
        self.assertEqual([h.id for h in binding_hints(report)], ["evidence.unbound"])

    def test_reported_mode_mutation_stays_indeterminate(self) -> None:
        report = self.report()
        # The command's caller cannot turn a proved chain into a different mode.

        mutated = proof_report(
            command=report.command,
            target=report.target,
            invocation=report.invocation,
            outputs=report.outputs,
            actual_mode="unproved",
            events=report.events,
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

    def _sidecar_report(
        self, state, data, scope, cached=False, tamper=False, reverse=False, swap=False
    ):
        action = replace(self.action, scope=scope)
        check = self.check
        installed = {self.app_name: self.app}
        name = self.app_name + ".verdict.axioms"
        sidecar = self.app.with_name("app.verdict.axioms")
        if state != "absent":
            check = replace(check, outputs=(self.source, name))
        build = Build(
            self.target, self.invocation, self.root / "bin", "d" * 64, "c" * 64
        )
        record = None
        if state not in ("absent", "unpublished"):
            sidecar.write_bytes(b"forged" if tamper else data)
            digest = sha256(data).hexdigest()
            installed[name] = sidecar
            action = replace(
                action,
                publication={
                    **action.publication,
                    "outputs": list(installed),
                    "lengths": {self.app_name: len(self.data), name: len(data)},
                },
                sha256={**action.sha256, name: digest},
            )
            if state != "uninspected":
                record = BinaryOutputs(
                    build,
                    self.app,
                    sidecar,
                    digest,
                    action.sha256[self.app_name],
                    "opt",
                )

        records = (execution(action),)
        if cached:
            origin = replace(
                action,
                invocation="cold",
                validation={**action.validation, "execution_id": "original"},
            )
            action = replace(
                action, producer={**action.producer, "cache_producer": "original"}
            )
            records = (execution(action, cached=True), execution(origin))
        outputs = tuple(installed.values())
        if reverse:
            outputs = outputs[::-1]
        if swap:
            installed = {self.app_name: sidecar, name: self.app}
        chain = replace(
            self.chain,
            action=action,
            actions=(check, self.copy),
            installed=installed,
            execution_index=ExecutionIndex(trusted_records=records, complete=True),
            cache_records=records if cached else (),
            cache_complete=cached,
        )
        return proof_report(
            command=self.report().command,
            events=self.events(*outputs),
            bin_root=None if swap else build.bin_root,
            inputs_digest=build.inputs_digest,
            configuration_digest=build.configuration_digest,
            binary_outputs=record,
            target=self.target,
            invocation=self.invocation,
            outputs=outputs,
            actual_mode="proved",
            corroboration=chain,
        )

    def test_reordered_outputs_preserve_identity(self):
        report = self._sidecar_report(
            "present", FOREIGN, self.action.scope, reverse=True
        )
        self.assertEqual(report.verdict, "verified", report.diagnostics)
        self.assertEqual(report.scope, "conditional-mir")
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                swapped = self._sidecar_report(
                    "uninspected",
                    self.data,
                    self.action.scope,
                    reverse=reverse,
                    swap=True,
                )
                self.assertEqual(swapped.verdict, "indeterminate")
                self.assertTrue(swapped.diagnostics)
                self.assertTrue(binding_hints(swapped))

    def test_sidecar_mutation_stays_indeterminate(self) -> None:
        report = self._sidecar_report(
            "uninspected", FOREIGN, self.action.scope, tamper=True
        )
        self.assertEqual(report.verdict, "indeterminate")
        self.assertFalse(report.corroborated)

    def test_unsupported_scope_cannot_verify(self) -> None:
        for scope in (
            {"guarantee": "whole-program\x1b[2J"},
            {"guarantee": "other"},
            {"guarantee": "main-mir", "unknowns": ["foreign contracts"]},
        ):
            with self.subTest(scope=scope):
                report = self._sidecar_report("absent", b"", scope)
                self.assertEqual(
                    (report.verdict, report.scope), ("indeterminate", "unknown")
                )
                self.assertIsNone(report.corroboration_scope)
                self.assertIn(
                    "Unsupported reviewed proof scope", " ".join(report.diagnostics)
                )
                self.assertEqual(verdict_hint(report).id, "proof.review")

    def test_sidecar_scope_and_projection(self) -> None:
        logic = b"this verdict is conditional: its proofs may use these axioms\n\nPrim.Axiom.lem\n"
        unknown = "Inspected assumptions sidecar has unknown scope"
        unbound = "Assumption evidence is unbound"
        for guarantee in ("main-mir", "conditional-mir"):
            main = guarantee == "main-mir"
            mismatch = "Reviewed guarantee differs from conditional MIR evidence"
            cases = (
                (
                    "absent",
                    b"",
                    guarantee,
                    unbound,
                    ["unbound"] if main else ["unbound", "review"],
                ),
                (
                    "unpublished",
                    b"",
                    "unknown",
                    "Independent proof chain unavailable: Producer assumptions sidecar was not published",
                    ["unbound", "unpublished"],
                ),
                (
                    "uninspected",
                    FOREIGN,
                    "unknown",
                    "Published assumptions sidecar was not inspected",
                    ["unbound", "uninspected"],
                ),
                (
                    "foreign",
                    FOREIGN,
                    "conditional-mir",
                    mismatch if main else None,
                    ["conditional_mir"],
                ),
                ("logic", logic, "unknown", unknown, ["unknown_scope"]),
                ("empty", b"", "unknown", unknown, ["unknown_scope"]),
                (
                    "bom",
                    b"\xef\xbb\xbf" + FOREIGN,
                    "unknown",
                    unknown,
                    ["unknown_scope"],
                ),
                (
                    "crlf",
                    FOREIGN.replace(b"\n", b"\r\n"),
                    "unknown",
                    unknown,
                    ["unknown_scope"],
                ),
                ("other", b"?", "unknown", unknown, ["unknown_scope"]),
            )
            for cached in (False, True):
                for state, data, scope, diagnostic, hints in cases:
                    with self.subTest(guarantee=guarantee, cached=cached, state=state):
                        report = self._sidecar_report(
                            state, data, {"guarantee": guarantee}, cached
                        )
                        verified = state != "unpublished"
                        self.assertEqual(
                            report.verdict,
                            "verified" if verified else "indeterminate",
                            report.diagnostics,
                        )
                        self.assertEqual(report.scope, scope)
                        self.assertEqual(
                            report.corroboration_scope, guarantee if verified else None
                        )
                        self.assertEqual(
                            report.assumptions,
                            None if "unbound" in hints else data.decode(),
                        )
                        if diagnostic:
                            self.assertIn(diagnostic, report.diagnostics)
                        else:
                            self.assertEqual(
                                report.diagnostics,
                                ("Proof chain independently corroborated",),
                            )
                        reasons = [f"evidence.{key}" for key in hints]
                        fields = {
                            k: getattr(report, k)
                            for k in (
                                "verdict",
                                "requested_mode",
                                "actual_mode",
                                "scope",
                                "freshness",
                            )
                        }
                        projected = _projection(
                            json.dumps(dict(fields, reason_ids=reasons)).encode()
                        )
                        for result in (report, projected):
                            self.assertEqual(result.scope, scope)
                            self.assertEqual(
                                verdict_hint(result).id,
                                "proof.verified" if verified else "proof.review",
                            )
                            self.assertEqual(
                                [h.id for h in binding_hints(result)], reasons
                            )

    def test_action_identity_mutation_stays_indeterminate(self) -> None:
        forged = replace(self.action, invocation="other")
        report = self.report(replace(self.chain, action=forged))
        self.assertEqual(report.verdict, "indeterminate")
        self.assertFalse(report.corroborated)

    def test_caller_mode_has_no_authority_without_chain(self) -> None:
        from pyrattl.project import CommandResult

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

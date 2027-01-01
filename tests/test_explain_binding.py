"""Synthetic evidence only. No compiler or Bazel invocation."""

import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl.explain_binding import binding_hints
from pyrattl.explain_catalog import Hint, hint
from pyrattl.project import CommandResult
from pyrattl.proof import BinaryOutputs, Build, ProofReport, proof_report

_CONTRACT = (
    b"this verdict is conditional: the program's MIR keeps `main`'s contract "
    b"if these axioms hold\n\nprivate_contract\n"
)


class BindingHintTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        build = Build("//:app", "one", root, "inputs", "config")
        binary = build.executable()
        binary.write_bytes(b"binary")
        sidecar = binary.with_name("app.verdict.axioms")
        sidecar.write_bytes(_CONTRACT)
        self.record = BinaryOutputs(
            build,
            binary,
            sidecar,
            sha256(_CONTRACT).hexdigest(),
            sha256(b"binary").hexdigest(),
        )

    def _report(self, record: BinaryOutputs, *, lookup: bool = True) -> ProofReport:
        build = record.build
        outputs = (record.executable,)
        if record.sidecar is not None:
            outputs += (record.sidecar,)
        return proof_report(
            command=CommandResult(("bazel",), build.bin_root, 0, b"", b""),
            target=build.target,
            invocation=build.invocation,
            outputs=outputs,
            actual_mode="proved",
            bin_root=build.bin_root,
            inputs_digest=build.inputs_digest,
            configuration_digest=build.configuration_digest,
            binary_outputs=record if lookup else None,
        )

    def test_stale_sidecar_differs_from_absent_lookup(self) -> None:
        stale = self._report(replace(self.record, sidecar_sha256="0" * 64))
        self.assertEqual(stale.freshness, "stale")
        self.assertEqual(binding_hints(stale), (hint("evidence.stale"),))
        unbound = self._report(self.record, lookup=False)
        self.assertEqual(unbound.freshness, "unbound")
        (check,) = binding_hints(unbound)
        self.assertEqual(check.id, "evidence.unbound")
        self.assertIn("lookup", check.next_step)

    def test_missing_sidecar(self) -> None:
        report = self._report(replace(self.record, sidecar=None, sidecar_sha256=None))
        first, second = binding_hints(report)
        self.assertEqual(first.id, "evidence.unbound")
        self.assertEqual(second, hint("evidence.missing"))

    def test_fresh_conditional_mir(self) -> None:
        report = self._report(self.record)
        self.assertEqual(report.assumptions, _CONTRACT.decode())
        (check,) = binding_hints(report)
        self.assertIsInstance(check, Hint)
        self.assertIn("conditional MIR", check.summary)
        self.assertIn("no guarantee about the native executable", check.summary)
        self.assertNotIn("private_contract", repr(check))
        self.assertEqual(report.verdict, "indeterminate")

    def test_fresh_unknown_scope(self) -> None:
        self.assertIsNotNone(self.record.sidecar)
        assert self.record.sidecar is not None
        self.record.sidecar.write_bytes(b"")
        report = self._report(
            replace(self.record, sidecar_sha256=sha256(b"").hexdigest())
        )
        self.assertEqual(report.freshness, "fresh")
        self.assertEqual(report.scope, "unknown")
        self.assertEqual(
            [check.id for check in binding_hints(report)], ["evidence.unknown_scope"]
        )

    def test_exact_output_diagnostic_and_private_fallback(self) -> None:
        report = self._report(self.record, lookup=False)
        known = "Expected one target-named output"
        private = f"{known}: {self.record.executable} {self.record.executable_sha256}\nprivate_contract"
        unknown = binding_hints(replace(report, diagnostics=(private, "other")))
        self.assertEqual(
            unknown, binding_hints(replace(report, diagnostics=("unknown",)))
        )
        self.assertEqual(
            [check.id for check in unknown], ["evidence.unbound", "evidence.review"]
        )
        checks = binding_hints(replace(report, diagnostics=(known, known, private)))
        self.assertEqual(
            [check.id for check in checks],
            ["evidence.unbound", "evidence.outputs", "evidence.review"],
        )
        for value in (
            str(self.record.executable),
            str(self.record.executable_sha256),
            "private_contract",
        ):
            self.assertNotIn(value, repr(checks))

    def test_unreadable_sidecar(self) -> None:
        self.assertIsNotNone(self.record.sidecar)
        assert self.record.sidecar is not None
        self.record.sidecar.write_bytes(b"\xff")
        report = self._report(
            replace(self.record, sidecar_sha256=sha256(b"\xff").hexdigest())
        )
        self.assertEqual(
            [check.id for check in binding_hints(report)],
            ["evidence.unbound", "evidence.unreadable"],
        )

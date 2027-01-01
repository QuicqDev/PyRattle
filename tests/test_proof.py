import json
import os
import unittest
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl._assumptions import BinaryOutputs, Build
from pyrattl.project import CommandResult, Project
from pyrattl.proof import ProofReport, proof_report

TARGET = "//:app"
FOREIGN = (
    b"this verdict is conditional: the program's MIR keeps `main`'s contract "
    b"if these axioms hold\n\nexample\n    continuation\n"
)


class ProofTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.command = CommandResult(("bazel", "build", TARGET), self.root, 0, b"", b"")
        self.build = Build(TARGET, "one", self.root, "inputs", "config")
        self.binary = self.build.executable()
        self.binary.write_bytes(b"binary")
        self.sidecar = self.root / "app.verdict.axioms"
        self.sidecar.write_bytes(FOREIGN)
        self.record = BinaryOutputs(
            self.build, self.binary, self.sidecar, sha256(FOREIGN).hexdigest()
        )

    def report(
        self,
        record: BinaryOutputs,
        outputs: tuple[Path, ...] | None = None,
        invocation: str = "one",
    ) -> ProofReport:
        return proof_report(
            command=self.command,
            target=TARGET,
            invocation=invocation,
            outputs=(self.binary, self.sidecar) if outputs is None else outputs,
            actual_mode="proved",
            upstream_revision="revision",
            tool_versions=(("bazel", "fixture"),),
            inputs_digest="inputs",
            configuration_digest="config",
            bin_root=self.root,
            binary_outputs=record,
            executable_sha256=sha256(b"binary").hexdigest(),
        )

    def test_fake_tool_cannot_establish_verification(self) -> None:
        tool = self.root / "bazel"
        tool.write_text("#!/bin/sh\nprintf 'verified'\nprintf '\\377' >&2\n")
        tool.chmod(0o700)
        command = Project(self.root, bazel=tool).invoke("bazel", "build", TARGET)
        report = proof_report(
            command=command,
            target=TARGET,
            invocation="one",
            outputs=(self.binary, self.sidecar),
        )
        self.assertIs(report.command, command)
        self.assertEqual(command.stderr, b"\xff")
        self.assertEqual(report.verdict, "indeterminate")
        self.assertIsNone(report.actual_mode)
        self.assertIsNone(report.upstream_revision)
        self.assertIsNone(report.assumptions)
        self.assertEqual(report.freshness, "unbound")
        self.assertEqual(
            dict(report.artifact_digests)[self.binary], sha256(b"binary").hexdigest()
        )
        with self.assertRaises(FrozenInstanceError):
            report.target = "//:other"  # ty: ignore[invalid-assignment]

    def test_cache_needs_current_binding(self) -> None:
        os.utime(self.sidecar, (1, 1))
        for invocation in ("one", "two"):
            record = replace(
                self.record, build=replace(self.build, invocation=invocation)
            )
            report = self.report(record, invocation=invocation)
            self.assertEqual(report.verdict, "indeterminate")
            self.assertEqual(report.tool_versions, (("bazel", "fixture"),))
            self.assertEqual(report.inputs_digest, "inputs")
            self.assertEqual(report.upstream_revision, "revision")
            self.assertEqual(report.evidence_source, self.sidecar)
            self.assertEqual(report.scope, "conditional-mir")
            self.assertEqual(report.assumptions, FOREIGN.decode())
            self.assertEqual(report.freshness, "fresh")
        self.assertEqual(self.report(self.record, invocation="two").freshness, "stale")

    def test_mismatched_metadata(self) -> None:
        for record in (
            replace(self.record, build=replace(self.build, target="//:other")),
            replace(self.record, build=replace(self.build, inputs_digest="changed")),
            replace(
                self.record, build=replace(self.build, configuration_digest="changed")
            ),
            replace(
                self.record, build=replace(self.build, bin_root=self.root / "other")
            ),
            replace(self.record, executable=self.root / "other"),
            replace(self.record, sidecar=self.root / "other"),
            replace(self.record, sidecar_sha256="wrong"),
        ):
            with self.subTest(record=record):
                report = self.report(record)
                self.assertEqual(report.freshness, "stale")
                self.assertIsNone(report.assumptions)
                self.assertEqual(report.verdict, "indeterminate")

    def test_conflicting_executable_identities(self) -> None:
        report = self.report(replace(self.record, executable_sha256="0" * 64))
        self.assertEqual(report.freshness, "stale")
        self.assertIsNone(report.assumptions)
        self.assertEqual(report.verdict, "indeterminate")

    def test_missing_identity_cannot_establish_freshness(self) -> None:
        for build in (
            replace(self.build, inputs_digest=None),
            replace(self.build, configuration_digest=" "),
        ):
            report = self.report(replace(self.record, build=build))
            self.assertEqual(report.freshness, "unbound")
            self.assertIsNone(report.assumptions)

    def test_missing_partial_and_ambiguous_outputs(self) -> None:
        for outputs in (
            (),
            (self.binary,),
            (self.sidecar,),
            (self.binary, self.sidecar, self.binary),
            (self.binary, self.sidecar, self.root / "other"),
        ):
            report = self.report(self.record, outputs)
            self.assertIsNone(report.assumptions)
            self.assertEqual(report.verdict, "indeterminate")
        self.assertEqual(
            self.report(replace(self.record, sidecar_sha256=None)).freshness, "unbound"
        )
        self.binary.write_bytes(b"changed")
        self.assertIsNone(self.report(self.record).assumptions)
        self.binary.write_bytes(b"binary")
        self.sidecar.unlink()
        self.assertEqual(self.report(self.record).freshness, "unbound")

    def test_sidecar_alone_cannot_bind_the_executable(self) -> None:
        report = proof_report(
            command=self.command,
            target=TARGET,
            invocation="one",
            outputs=(self.binary, self.sidecar),
            bin_root=self.root,
            binary_outputs=self.record,
        )
        self.assertEqual(report.freshness, "unbound")
        self.assertIsNone(report.assumptions)
        self.assertEqual(report.scope, "unknown")
        self.assertEqual(report.verdict, "indeterminate")

    def test_failed_command_ignores_remaining_files(self) -> None:
        self.command = replace(self.command, returncode=1, stderr=b"build error")
        report = self.report(self.record)
        self.assertEqual(report.verdict, "indeterminate")
        self.assertEqual(report.artifact_digests, ())
        self.assertIsNone(report.assumptions)
        self.assertIn("Build failed", report.diagnostics[0])

    def test_modes_and_explicit_opt_in(self) -> None:
        with self.assertRaises(ValueError):
            proof_report(
                command=self.command,
                target=TARGET,
                invocation="one",
                requested_mode="unproved",
            )
        skipped = proof_report(
            command=self.command,
            target=TARGET,
            invocation="one",
            requested_mode="unproved",
            allow_unproved=True,
        )
        self.assertEqual(skipped.verdict, "skipped")
        self.assertIsNone(skipped.actual_mode)
        unexpected = proof_report(
            command=self.command,
            target=TARGET,
            invocation="one",
            actual_mode="unproved",
        )
        self.assertEqual(unexpected.verdict, "skipped")
        self.assertIn("Unproved build observed without opt-in", unexpected.diagnostics)
        mismatch = proof_report(
            command=self.command,
            target=TARGET,
            invocation="one",
            requested_mode="unproved",
            allow_unproved=True,
            actual_mode="proved",
        )
        self.assertEqual(mismatch.verdict, "indeterminate")

    def test_invalid_identity(self) -> None:
        for target, invocation in (("//...", "one"), (TARGET, " ")):
            with self.assertRaises(ValueError):
                proof_report(command=self.command, target=target, invocation=invocation)


class CorroboratedProofTests(unittest.TestCase):
    def setUp(self) -> None:
        from pyrattl._actions import ActionRecord, PlannedAction
        from pyrattl._execution_index import Execution, ExecutionIndex

        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.app = self.root / "bin/pkg/app"
        self.app.parent.mkdir(parents=True)
        self.data = b"checked"
        self.app.write_bytes(self.data)
        self.target = "//pkg:app"
        self.invocation = "build"
        self.source = "bin/pkg/app.verdict"
        self.app_name = "bin/pkg/app"
        digest = sha256(self.data).hexdigest()
        self.check = PlannedAction(
            "check", "RattleVerdict", self.target, "opt", ("main.rt",), (self.source,)
        )
        self.copy = PlannedAction(
            "copy",
            "RattlePublish",
            self.target,
            "opt",
            (self.source,),
            (self.app_name,),
        )
        self.action = ActionRecord(
            workspace="repo@revision",
            invocation=self.invocation,
            target=self.target,
            configuration={"id": "opt", "digest": "c" * 64},
            inputs={"files": ["main.rt"], "digest": "d" * 64, "dependencies": {}},
            producer={
                "action_key": "check",
                "mnemonic": "RattleVerdict",
                "output": self.source,
                "sha256": digest,
                "revision": "rev",
                "toolchain": "rattle",
                "rule_version": "v1",
            },
            validation={
                "execution_id": "one",
                "command": "rattle verdict",
                "flags": [],
                "required_checks": ["proof"],
                "passed_checks": ["proof"],
                "dependencies_complete": True,
                "checked_dependencies": {},
            },
            publication={
                "action_key": "copy",
                "input": self.source,
                "input_sha256": digest,
                "executable": self.app_name,
                "outputs": [self.app_name],
                "lengths": {self.app_name: len(self.data)},
                "output_group": "default",
                "result": "succeeded",
            },
            sha256={self.app_name: digest},
            scope={"guarantee": "main-mir"},
        )
        done = replace(
            self.action,
            validation={
                **self.action.validation,
                "events": "complete",
                "result": "proved",
            },
        )
        self.index = ExecutionIndex(
            trusted_records=[Execution(done, 0, False)], complete=True
        )
        self.chain = __import__(
            "pyrattl.proof", fromlist=["ProofCorroboration"]
        ).ProofCorroboration(
            action=self.action,
            actions=(self.check, self.copy),
            execution_index=self.index,
            workspace="repo@revision",
            installed={self.app_name: self.app},
            reviewed=True,
        )

    def events(self, *outputs: Path) -> bytes:
        files = [{"uri": output.as_uri()} for output in outputs]
        records: list[dict[str, object]] = [
            {
                "id": {"started": {}},
                "started": {"command": "build", "uuid": self.invocation},
            },
            {
                "id": {
                    "targetCompleted": {
                        "label": self.target,
                        "configuration": {"id": "opt"},
                    }
                },
                "completed": {
                    "success": True,
                    "outputGroup": [{"name": "default", "inlineFiles": files}],
                },
            },
            {
                "id": {"buildFinished": {}},
                "finished": {"exitCode": {"name": "SUCCESS"}},
                "lastMessage": True,
            },
        ]
        records[0]["children"] = [record["id"] for record in records[1:]]
        return b"\n".join(json.dumps(record).encode() for record in records)

    def report(self, chain=None):
        return proof_report(
            command=CommandResult(
                ("bazel", "build", self.target), self.root, 0, b"", b""
            ),
            target=self.target,
            invocation=self.invocation,
            outputs=(self.app,),
            actual_mode="proved",
            events=self.events(self.app),
            corroboration=self.chain if chain is None else chain,
        )

    def test_complete_reviewed_chain_is_verified(self) -> None:
        report = self.report()
        self.assertEqual(report.verdict, "verified")
        self.assertTrue(report.corroborated)
        self.assertEqual(report.scope, "main-mir")
        self.assertIn("independently corroborated", " ".join(report.diagnostics))

    def test_unreviewed_or_forged_chain_stays_indeterminate(self) -> None:
        for chain in (
            replace(self.chain, reviewed=False),
            replace(self.chain, installed={self.app_name: self.root / "other"}),
            replace(
                self.chain,
                action=replace(
                    self.action,
                    producer={
                        **self.action.producer,
                        "output": self.app_name + ".unproved",
                    },
                ),
            ),
        ):
            with self.subTest(chain=chain):
                report = self.report(chain)
                self.assertEqual(report.verdict, "indeterminate")
                self.assertFalse(report.corroborated)
                self.assertIn(
                    "Independent proof chain unavailable", " ".join(report.diagnostics)
                )

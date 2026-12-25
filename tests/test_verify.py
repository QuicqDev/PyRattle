import os
import sys
import tempfile
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from pyrattl import Program
from pyrattl.build import BuildResult
from pyrattl.project import CommandResult, Project
from pyrattl.proof import BinaryOutputs, Build, ProofProvenance, proof_report
from pyrattl.verify import verify


class VerifyTests(unittest.TestCase):
    def test_success_forwards_evidence_and_stays_indeterminate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "MODULE.bazel").touch()
            bazel = Path(sys.executable)
            project = Project(root, bazel=bazel)
            target = "//example:app"
            invocation = str(uuid4())
            command = CommandResult(
                argv=(str(bazel), "build", f"--invocation_id={invocation}", target),
                cwd=root,
                returncode=0,
                stdout=b"Build completed successfully",
                stderr=b"",
            )
            executable = root / "bazel-bin" / "example" / "app"
            executable.parent.mkdir(parents=True)
            executable.touch()
            outputs = (executable, executable.with_suffix(".listing"))
            outputs[1].touch()
            result = BuildResult(
                command=command,
                target=target,
                executable=executable,
                program=Program(executable),
                events=b"fixture events",
                diagnostics=(),
                invocation=invocation,
                outputs=outputs,
            )
            with (
                patch.object(project, "build", return_value=result) as build,
                patch("pyrattl.verify.proof_report", wraps=proof_report) as assess,
            ):
                report = verify(project, target)

            build.assert_called_once_with(target)
            assess.assert_called_once()
            self.assertEqual(assess.call_args.kwargs["build_diagnostics"], ())
            self.assertIsNone(assess.call_args.kwargs["binary_outputs"])
            self.assertEqual(report.target, target)
            self.assertEqual(report.invocation, invocation)
            self.assertEqual(report.verdict, "indeterminate")
            self.assertEqual(report.command, command)
            self.assertEqual(report.outputs, outputs)
            self.assertEqual(report.events, result.events)

    def test_rejects_flags_before_launching_a_tool(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Project(directory, bazel=sys.executable)
            with patch.object(project, "invoke") as invoke:
                with self.assertRaises(ValueError):
                    verify(project, "--norun_validations")
                invoke.assert_not_called()

    @unittest.skipUnless(os.name == "posix", "fake Bazel uses a shell script")
    def test_failed_bazel_build_preserves_raw_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "MODULE.bazel").touch()
            bazel = root / "fake bazel"
            bazel.write_text(
                "#!/bin/sh\nprintf 'build failed' >&2\nexit 1\n", encoding="utf-8"
            )
            bazel.chmod(0o700)
            report = verify(Project(root, bazel=bazel), "//:app")

            self.assertEqual(report.verdict, "indeterminate")
            self.assertEqual(report.command.argv[0], str(bazel))
            self.assertIn("build", report.command.argv)
            self.assertIn("//:app", report.command.argv)
            self.assertEqual(report.command.returncode, 1)
            self.assertEqual(report.command.stderr, b"build failed")


_BINARY = b"#!/bin/sh\nexit 0\n"
_FOREIGN = (
    b"this verdict is conditional: the program's MIR keeps `main`'s contract "
    b"if these axioms hold\n\naxiom pkg::read, of the symbol `read`\n    contract\n"
)
_BAZEL = """
import json, sys
from pathlib import Path
assert sys.argv[1] == "build" and sys.argv[-1] == "//pkg:app"
args = dict(arg.split("=", 1) for arg in sys.argv[2:-1])
root = Path("bazel-out/opt/bin/pkg").resolve()
files = [{"uri": (root / name).as_uri()} for name in Path("outputs").read_text().split()]
events = [
    {"id": {"started": {}}, "started": {"command": "build", "uuid": args["--invocation_id"]}},
    {"id": {"targetCompleted": {"label": "//pkg:app", "configuration": {"id": "opt"}}},
     "completed": {"success": True, "outputGroup": [{"name": "default", "inlineFiles": files}]}},
    {"id": {"buildFinished": {}}, "finished": {"exitCode": {"name": "SUCCESS"}}, "lastMessage": True},
]
events[0]["children"] = [event["id"] for event in events[1:]]
Path(args["--build_event_json_file"]).write_text("\\n".join(map(json.dumps, events)))
print("verified")
"""


@unittest.skipUnless(os.name == "posix", "fixture uses executable scripts")
class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        bazel = root / "bazel"
        bazel.write_text(f"#!{sys.executable}\n" + _BAZEL)
        bazel.chmod(0o700)
        self.project = Project(root, bazel=bazel, timeout=10)
        self.bin = root / "bazel-out/opt/bin"
        self.binary = self.bin / "pkg/app"
        self.binary.parent.mkdir(parents=True)
        self.binary.write_bytes(_BINARY)
        self.binary.chmod(0o700)
        self.sidecar = self.binary.with_suffix(".verdict.axioms")
        self.sidecar.write_bytes(_FOREIGN)
        self.outputs = root / "outputs"
        self.outputs.write_text("app app.verdict.axioms")
        self.data: bytes | None = _FOREIGN
        self.provenance = ProofProvenance(
            self.bin,
            "inputs",
            "configuration",
            self.lookup,
            "revision",
            (("bazel", "fixture"),),
            "proved",
        )

    def lookup(self, target: str, invocation: str) -> BinaryOutputs:
        return BinaryOutputs(
            Build(target, invocation, self.bin, "inputs", "configuration"),
            self.binary,
            self.sidecar if self.data is not None else None,
            sha256(self.data).hexdigest() if self.data is not None else None,
            sha256(_BINARY).hexdigest(),
            bazel_configuration_id="opt",
        )

    def test_forged_success_cannot_verify_even_with_fresh_assumptions(self) -> None:
        for binary, freshness in ((_BINARY, "fresh"), (b"substituted", "stale")):
            with self.subTest(freshness=freshness):
                self.binary.write_bytes(binary)
                report = self.project.check("//pkg:app", provenance=self.provenance)
                self.assertEqual(report.command.returncode, 0)
                self.assertEqual(report.command.stdout, b"verified\n")
                self.assertEqual(report.outputs, (self.binary, self.sidecar))
                self.assertEqual(report.freshness, freshness)
                self.assertEqual(report.verdict, "indeterminate")

    def test_current_and_cached_default_outputs(self) -> None:
        for data, status in (
            (_FOREIGN, "present"),
            (
                (
                    b"this verdict is conditional: its proofs may use these axioms\n"
                    b"\nPrim.Axiom.lem\n"
                ),
                "present",
            ),
            (b"", "empty"),
            (None, "missing"),
            (b"\xff", "unreadable"),
        ):
            self.data = data
            if data is not None:
                self.sidecar.write_bytes(data)
            self.outputs.write_text("app" if data is None else "app app.verdict.axioms")
            previous = ""
            for cached in (False, True):
                if cached:
                    for path in (self.binary, self.sidecar):
                        os.utime(path, (1, 1))
                report = self.project.check("//pkg:app", provenance=self.provenance)
                self.assertNotEqual(previous, report.invocation)
                previous = report.invocation
                self.assertEqual(report.verdict, "indeterminate")
                self.assertEqual(report.actual_mode, "proved")
                self.assertEqual(report.upstream_revision, "revision")
                self.assertEqual(report.tool_versions, (("bazel", "fixture"),))
                self.assertEqual(report.evidence_source, self.sidecar)
                assert report.evidence is not None
                self.assertEqual(report.evidence.status, status)
                self.assertEqual(
                    report.scope, "conditional-mir" if data == _FOREIGN else "unknown"
                )
                valid = status in ("present", "empty")
                self.assertEqual(report.freshness, "fresh" if valid else "unbound")
                self.assertEqual(
                    report.assumptions,
                    data.decode() if valid and data is not None else None,
                )

    def test_replay_and_mismatched_provenance(self) -> None:
        first = self.project.check("//pkg:app", provenance=self.provenance)
        old = self.lookup(first.target, first.invocation)
        for context in (
            replace(self.provenance, lookup=lambda *_: old),
            replace(self.provenance, inputs_digest="other"),
            replace(self.provenance, configuration_digest="other"),
            replace(self.provenance, bin_root=self.bin / "other"),
        ):
            report = self.project.check("//pkg:app", provenance=context)
            self.assertEqual(report.freshness, "stale")
            self.assertIsNone(report.assumptions)
            self.assertEqual(report.verdict, "indeterminate")
        for path in (self.binary, self.sidecar):
            original = path.read_bytes()
            path.write_bytes(b"changed")
            report = self.project.check("//pkg:app", provenance=self.provenance)
            self.assertEqual(report.freshness, "stale")
            self.assertIsNone(report.assumptions)
            path.write_bytes(original)

    def test_conflicting_events_cannot_bind_assumptions(self) -> None:
        result = self.project.build("//pkg:app")
        record = self.lookup(result.target, result.invocation)
        events = result.events
        self.sidecar.with_name("other").write_bytes(_FOREIGN)
        for stream, diagnostics in (
            (events.replace(result.invocation.encode(), b"previous"), ()),
            (
                events.replace(b'"exitCode":', b'"overallSuccess": false, "exitCode":'),
                (),
            ),
            (
                events.replace(
                    b'"name": "SUCCESS"', b'"name": "SUCCESS", "code": false'
                ),
                (),
            ),
            (
                events.replace(
                    b'"success": true', b'"success": true, "failureDetail": {}'
                ),
                (),
            ),
            (events.replace(b'"exitCode":', b'"failureDetail": {}, "exitCode":'), ()),
            (events.replace(b'"opt"', b'"other"'), ()),
            (events.replace(b'"children"', b'"unannounced"'), ()),
            (events.replace(b"app.verdict.axioms", b"app"), ()),
            (events.replace(b"app.verdict.axioms", b"other"), ()),
            (events.replace(b"//pkg:app", b"//pkg:other"), ()),
            (events, ("Rejected build outputs",)),
            (b"", ()),
        ):
            with self.subTest(stream=stream, diagnostics=diagnostics):
                report = proof_report(
                    command=result.command,
                    target=result.target,
                    invocation=result.invocation,
                    outputs=result.outputs,
                    events=stream,
                    build_diagnostics=diagnostics,
                    inputs_digest="inputs",
                    configuration_digest="configuration",
                    bin_root=self.bin,
                    binary_outputs=record,
                )
                self.assertEqual(report.freshness, "unbound")
                self.assertIsNone(report.assumptions)
                self.assertEqual(report.verdict, "indeterminate")
                self.assertEqual(report.events, stream)

    def test_independent_record_unavailable(self) -> None:
        def unavailable(target: str, invocation: str) -> None:
            raise FileNotFoundError("fixture metadata")

        report = self.project.check(
            "//pkg:app", provenance=replace(self.provenance, lookup=unavailable)
        )
        self.assertEqual(report.command.stdout, b"verified\n")
        self.assertEqual(report.verdict, "indeterminate")
        self.assertEqual(report.freshness, "unbound")
        self.assertIsNone(report.assumptions)
        self.assertIn("fixture metadata", report.diagnostics[0])

    def test_rejected_outputs_bypass_lookup(self) -> None:
        def unexpected(target: str, invocation: str) -> BinaryOutputs:
            raise AssertionError("invalid build")

        self.outputs.write_text("app app app.verdict.axioms")
        report = self.project.check(
            "//pkg:app", provenance=replace(self.provenance, lookup=unexpected)
        )
        self.assertEqual(report.verdict, "indeterminate")
        self.assertIsNone(report.assumptions)
        self.assertTrue(report.diagnostics)

    def test_opt_in_before_build(self) -> None:
        context = replace(self.provenance, actual_mode="unproved")
        with patch.object(self.project, "invoke") as invoke:
            with self.assertRaises(ValueError):
                self.project.check("//pkg:app", requested_mode="unproved")
            with self.assertRaises(ValueError):
                self.project.check("//pkg:app", provenance=context)
            invoke.assert_not_called()
        report = self.project.check(
            "//pkg:app",
            provenance=context,
            requested_mode="unproved",
            allow_unproved=True,
        )
        self.assertEqual(report.verdict, "skipped")
        self.assertIsNone(report.assumptions)

"""Offline checks across the project, build, test and proof interfaces."""

import os
import sys
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl.build import build
from pyrattl.project import Project
from pyrattl.proof import BinaryOutputs, Build, ProofReport, proof_report
from pyrattl.verify import verify

TARGET = "//:program"
PROGRAM = b"#!/bin/sh\necho runnable\n"
FOREIGN = (
    "this verdict is conditional: the program's MIR keeps `main`'s contract "
    "if these axioms hold\nforeign::read\n"
)

# A separate process receives only the actual Bazel argv and workspace files.
BAZEL = r"""
import json
import sys
import uuid
from pathlib import Path

def option(name, default=None):
    for i, arg in enumerate(sys.argv):
        if arg == name:
            return sys.argv[i + 1]
        if arg.startswith(name + "="):
            return arg.split("=", 1)[1]
    return default

command = sys.argv[1]
if command == "info" and "bazel-bin" in sys.argv:
    print(Path("bazel-bin").resolve())
    sys.exit(0)

case = Path("scenario").read_text()
assert command in ("build", "test")
label = "//:program.tests" if command == "test" else "//:program"
assert label in sys.argv
invocation = option("--invocation_id")
assert uuid.UUID(invocation).version == 4
if case == "wrong-invocation":
    invocation = str(uuid.uuid4())
if case == "wrong-target":
    label = "//:another"
status = int(Path("status").read_text())
sys.stdout.buffer.write(b"verified\n")
sys.stderr.buffer.write(Path("diagnostic").read_bytes())

config = {"id": "abc123"}
target = {"label": label, "configuration": config}
events = []
def emit(key, value, payload, data):
    events.append({"id": {key: value}, payload: data})

emit("started", {}, "started", {"uuid": invocation, "command": command})
files = []
for name in Path("outputs").read_text().splitlines():
    path = Path("bazel-bin", name).resolve()
    files.append({"name": name, "uri": path.as_uri(),
                  "pathPrefix": ["bazel-out", "k8-fastbuild", "bin"]})
emit("namedSet", {"id": "0"}, "namedSetOfFiles", {"files": files})
group = {"name": "default", "fileSets": [{"id": "0"}]}
emit("targetCompleted", target, "completed",
     {"success": status in (0, 3), "outputGroup": [group]})
if command == "test":
    if status == 1:
        emit("targetSummary", target, "targetSummary",
             {"overallTestStatus": "FAILED_TO_BUILD"})
    else:
        attempt = "FAILED" if status else "PASSED"
        if case == "skipped":
            attempt = "NO_STATUS"
        emit("testResult", dict(target, run=1, shard=1, attempt=1), "testResult",
             {"status": attempt, "cachedLocally": case == "cached"})
        emit("testSummary", target, "testSummary",
             {"overallStatus": "FAILED" if status else "PASSED", "totalRunCount": 1,
              "totalNumCached": int(case == "cached")})
if case != "interrupted":
    name = {0: "SUCCESS", 1: "BUILD_FAILURE", 3: "TESTS_FAILED"}[status]
    emit("buildFinished", {}, "finished", {"exitCode": {"code": status, "name": name}})
    events[-1]["lastMessage"] = True
events[0]["children"] = [event["id"] for event in events[1:]]
with open(option("--build_event_json_file"), "w") as stream:
    for event in events:
        print(json.dumps(event), file=stream)
sys.exit(status)
"""


@unittest.skipUnless(os.name == "posix", "fixture uses executable scripts")
class ProjectRegressions(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory(prefix="outside project ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        bazel = self.root / "fake bazel"
        bazel.write_text(f"#!{sys.executable}\n" + BAZEL)
        bazel.chmod(0o700)
        self.project = Project(self.root, bazel=bazel, timeout=10)
        self.bin = self.root / "bazel-out/k8-fastbuild/bin"
        self.bin.mkdir(parents=True)
        (self.root / "bazel-bin").symlink_to(self.bin)
        self.app = self.bin / "program"
        self.app.write_bytes(PROGRAM)
        self.app.chmod(0o700)
        self.sidecar = self.bin / "program.verdict.axioms"
        self.sidecar.write_text(FOREIGN)
        self.scenario()

    def scenario(
        self,
        name: str = "success",
        *,
        outputs: tuple[str, ...] = ("program",),
        status: int = 0,
        diagnostic: bytes = b"",
    ) -> None:
        (self.root / "scenario").write_text(name)
        (self.root / "outputs").write_text("\n".join(outputs))
        (self.root / "status").write_text(str(status))
        (self.root / "diagnostic").write_bytes(diagnostic)

    def test_cached_program_is_runnable_but_does_not_prove_itself(self) -> None:
        os.utime(self.app, (1, 1))
        first = build(self.project, TARGET)
        self.assertEqual(first.command.returncode, 0)
        self.assertEqual(first.outputs, (self.app,))
        self.assertEqual(first.executable, self.app)
        if first.program is None:
            self.fail("expected a runnable program")
        self.assertEqual(first.program.run(timeout=5).stdout, "runnable\n")
        second = self.project.build(TARGET)
        self.assertNotEqual(first.invocation, second.invocation)
        self.assertEqual(first.executable, second.executable)
        report = verify(self.project, TARGET)
        self.assertEqual(report.command.stdout, b"verified\n")
        self.assertEqual(report.verdict, "indeterminate")
        self.assertIsNone(report.assumptions)

    def test_invalid_build_evidence(self) -> None:
        other = self.bin / "another"
        other.write_bytes(self.app.read_bytes())
        other.chmod(0o700)
        for case, outputs in (
            ("stale", ()),
            ("ambiguous", ("program", "another")),
            ("wrong-target", ("program",)),
            ("wrong-invocation", ("program",)),
            ("interrupted", ("program",)),
        ):
            with self.subTest(case=case):
                self.scenario(case, outputs=outputs)
                result = build(self.project, TARGET)
                self.assertIsNone(result.program)
                self.assertIsNone(result.executable)
                report = self.project.check(TARGET)
                self.assertTrue(report.events)
                self.assertIn(result.diagnostics[0], report.diagnostics)
                self.assertEqual(report.verdict, "indeterminate")
                self.assertIsNone(report.assumptions)

    def test_failed_target_requires_current_complete_events(self) -> None:
        self.scenario("failure", status=1)
        result = self.project.build(TARGET)
        events = result.events
        for stream in (
            events.replace(result.invocation.encode(), b"previous"),
            events.replace(TARGET.encode(), b"//:other"),
            events.replace(b'"success": false', b'"success": true'),
            events.replace(b'"code": 1', b'"code": true'),
            events.replace(b'"BUILD_FAILURE"', b'"INTERRUPTED"'),
            events.replace(b'"lastMessage": true', b'"lastMessage": false'),
            events[:-10],
            events + events,
        ):
            with self.subTest(stream=stream):
                report = proof_report(
                    command=result.command,
                    target=TARGET,
                    invocation=result.invocation,
                    events=stream,
                )
                self.assertEqual(report.verdict, "indeterminate")
                self.assertEqual(report.events, stream)
                self.assertIsNone(report.evidence)

    def test_skipped_request_cannot_mask_a_stale_build(self) -> None:
        self.scenario("wrong-invocation")
        report = self.project.check(
            TARGET, requested_mode="unproved", allow_unproved=True
        )
        self.assertEqual(report.verdict, "indeterminate")
        self.assertEqual(report.requested_mode, "unproved")
        self.assertTrue(report.diagnostics)

    def test_build_failures_preserve_diagnostics(self) -> None:
        for status, diagnostic in (
            (1, b"error: type mismatch\n  --> src/main.rt:2:4\n"),
            (1, b"proof failed: postcondition does not hold\n"),
            (1, b'{"severity":"error","message":\nunknown format\xff'),
            (8, b"Interrupted\n"),
        ):
            with self.subTest(diagnostic=diagnostic):
                self.scenario(
                    "interrupted" if status == 8 else "failure",
                    status=status,
                    diagnostic=diagnostic,
                )
                result = build(self.project, TARGET)
                self.assertIsNone(result.program)
                self.assertIsNone(result.executable)
                report = verify(self.project, TARGET)
                self.assertEqual(
                    report.verdict, "indeterminate" if status == 8 else "failed"
                )
                for command in (result.command, report.command):
                    self.assertEqual(command.returncode, status)
                    self.assertEqual(command.stderr, diagnostic)
                    self.assertEqual(command.stdout, b"verified\n")

                records = report.compiler_diagnostics
                self.assertEqual(records, result.compiler_diagnostics)
                self.assertEqual(b"".join(record.raw for record in records), diagnostic)
                if diagnostic.startswith(b"error:"):
                    record = records[0]
                    self.assertEqual(record.severity, "error")
                    self.assertEqual(
                        (record.path, record.line, record.column), ("src/main.rt", 2, 4)
                    )
                else:
                    self.assertIsNone(records[0].severity)

    def test_native_test_failure(self) -> None:
        self.scenario(status=3, diagnostic=b"assertion failed\n", outputs=())
        result = self.project.test("//:program.tests")
        self.assertEqual(result.target, "//:program.tests")
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.overall_status, "FAILED")
        self.assertEqual(result.command.returncode, 3)
        self.assertEqual(result.command.stderr, b"assertion failed\n")

    def test_native_test_outcomes(self) -> None:
        for case, status, expected in (
            ("success", 0, "passed"),
            ("cached", 0, "cached"),
            ("failure", 1, "build_failed"),
            ("interrupted", 0, "indeterminate"),
            ("wrong-invocation", 0, "indeterminate"),
            ("wrong-target", 0, "missing"),
            ("skipped", 0, "indeterminate"),
        ):
            with self.subTest(case=case):
                self.scenario(case, status=status, outputs=())
                result = self.project.test("//:program.tests")
                self.assertEqual(result.status, expected)
                self.assertTrue(result.events)
                self.assertIn(
                    "--invocation_id=" + result.invocation, result.command.argv
                )
                self.assertEqual(result.command.returncode, status)

    def test_unproved_requires_consent_and_stays_visible(self) -> None:
        with self.assertRaises(ValueError):
            self.project.check(TARGET, requested_mode="unproved")
        skipped = self.project.check(
            TARGET, requested_mode="unproved", allow_unproved=True
        )
        self.assertEqual(skipped.verdict, "skipped")
        self.assertIsNone(skipped.evidence)
        result = build(self.project, TARGET)
        with self.assertRaises(ValueError):
            proof_report(
                command=result.command,
                target=TARGET,
                invocation=result.invocation,
                requested_mode="unproved",
            )
        report = proof_report(
            command=result.command,
            target=TARGET,
            invocation=result.invocation,
            requested_mode="unproved",
            allow_unproved=True,
        )
        self.assertEqual(report.verdict, "skipped")
        observed = proof_report(
            command=result.command,
            target=TARGET,
            invocation=result.invocation,
            actual_mode="unproved",
        )
        self.assertEqual(observed.verdict, "skipped")
        self.assertFalse(observed.allow_unproved)
        self.assertTrue(any("opt-in" in message for message in observed.diagnostics))

    def test_cached_foreign_evidence_must_match_the_build(self) -> None:
        self.scenario(outputs=(self.app.name, self.sidecar.name))
        os.utime(self.sidecar, (1, 1))
        result = build(self.project, TARGET)
        expected = Build(TARGET, result.invocation, self.bin, "inputs", "config")
        current = BinaryOutputs(
            expected, self.app, self.sidecar, sha256(FOREIGN.encode()).hexdigest()
        )

        def assess(record: BinaryOutputs) -> ProofReport:
            return proof_report(
                command=result.command,
                target=TARGET,
                invocation=result.invocation,
                outputs=result.outputs,
                inputs_digest="inputs",
                configuration_digest="config",
                bin_root=self.bin,
                binary_outputs=record,
                executable_sha256=sha256(PROGRAM).hexdigest(),
            )

        for record in (
            current,
            replace(current, build=replace(expected, target="//:another")),
            replace(current, build=replace(expected, invocation="prior")),
            replace(current, executable=self.bin / "another"),
            replace(current, sidecar_sha256="0" * 64),
            replace(current, sidecar=None, sidecar_sha256=None),
        ):
            with self.subTest(record=record):
                report = assess(record)
                self.assertEqual(report.verdict, "indeterminate")
                self.assertEqual(
                    report.freshness, "fresh" if record == current else "stale"
                )
                self.assertEqual(
                    report.scope, "conditional-mir" if record == current else "unknown"
                )
                self.assertEqual(
                    report.assumptions, FOREIGN if record == current else None
                )

        # The path and event stream still match, but the executable changed.
        self.app.write_bytes(PROGRAM + b"# replaced\n")
        replaced = assess(current)
        self.assertEqual(replaced.freshness, "stale")
        self.assertIsNone(replaced.assumptions)
        self.assertEqual(replaced.verdict, "indeterminate")

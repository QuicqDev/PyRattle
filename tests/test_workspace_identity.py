"""Offline workspace isolation using the synthetic outside project."""

import json
import os
import runpy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl.build import BuildResult
from pyrattl.project import Project
from pyrattl.proof import ProofReport
from pyrattl.testing import TestResult

ACCEPTANCE = Path(__file__).resolve().parents[1] / "integration/project_acceptance.py"

BAZEL = r"""
import json
import sys
from pathlib import Path

root = Path.cwd()
tool = Path(sys.argv[0])
assert tool.parent == root
assert Path(".bazelversion").read_text().strip() == "9.3.1"
print(tool)
command, label = sys.argv[1], sys.argv[-1]
options = dict(arg.split("=", 1) for arg in sys.argv[2:-1] if "=" in arg)
invocation = options["--invocation_id"]
target = {"label": label, "configuration": {"id": root.name}}
events = []

def emit(kind, identity, field, payload):
    events.append({"id": {kind: identity}, field: payload})

emit("started", {}, "started", {"uuid": invocation, "command": command,
     "workspaceDirectory": str(root), "buildToolVersion": "9.3.1"})
status, name = 0, "SUCCESS"
if command == "test":
    assert label == "//native:checks"
    outcome = "PASSED"
    if root.name == "red":
        outcome = "FAILED"
        status, name = 3, "TESTS_FAILED"
    emit("targetCompleted", target, "completed", {"success": True})
    emit("testResult", dict(target, run=1, shard=1, attempt=1),
         "testResult", {"status": outcome})
    emit("testSummary", target, "testSummary",
         {"overallStatus": outcome, "totalRunCount": 1})
elif label == "//invalid:invalid":
    source = root / "invalid/src/main.rt"
    assert source.read_text().startswith("struct Point { x u8 }")
    print(f"error: expected `:`\n --> {source}:1:18", file=sys.stderr)
    status, name = 1, "BUILD_FAILURE"
    emit("targetCompleted", target, "completed", {"success": False})
else:
    assert label == "//:program"
    binary = root / "bazel-out/k8/bin/program"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text(f"#!/bin/sh\necho {root.name}\n")
    binary.chmod(0o700)
    group = {"name": "default", "inlineFiles": [{"uri": binary.as_uri()}]}
    emit("targetCompleted", target, "completed", {"success": True, "outputGroup": [group]})
emit("buildFinished", {}, "finished", {"exitCode": {"name": name, "code": status}})
events[0]["children"] = [event["id"] for event in events[1:]]
events[-1]["lastMessage"] = True
with open(options["--build_event_json_file"], "w") as stream:
    for event in events:
        print(json.dumps(event), file=stream)
sys.exit(status)
"""


@unittest.skipUnless(os.name == "posix", "uses executable fixture scripts")
class WorkspaceIdentity(unittest.TestCase):
    def setUp(self) -> None:
        self.cwd = Path.cwd()
        directory = TemporaryDirectory(prefix="outside projects ")
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, self.cwd)
        base = Path(directory.name).resolve()
        # Load the repository fixture even under isolated installed-wheel discovery.
        workspace = runpy.run_path(str(ACCEPTANCE))["workspace"]
        self.projects: dict[Path, Project] = {}
        self.invocations: set[str] = set()
        for name in ("red", "green"):
            root = base / name
            workspace(root, base / "rattle")
            tool = root / "bazel"
            tool.write_text(f"#!{sys.executable}\n" + BAZEL)
            tool.chmod(0o700)
            self.projects[root] = Project(root, bazel="bazel", timeout=10)
        self.assertEqual(Path.cwd(), self.cwd)

    def assert_origin(
        self, root: Path, result: BuildResult | TestResult | ProofReport, command: str
    ) -> None:
        self.assertEqual(Path.cwd(), self.cwd)
        self.assertEqual(result.command.cwd, root)
        self.assertEqual(result.command.argv[:2], (str(root / "bazel"), command))
        self.assertEqual(result.command.stdout, os.fsencode(root / "bazel") + b"\n")
        self.assertNotIn(result.invocation, self.invocations)
        self.invocations.add(result.invocation)
        self.assertIn(f"--invocation_id={result.invocation}", result.command.argv)
        started = json.loads(result.events.splitlines()[0])["started"]
        self.assertEqual(started["uuid"], result.invocation)
        self.assertEqual(started["workspaceDirectory"], str(root))
        self.assertEqual(started["command"], command)

    def test_interleaved_projects(self) -> None:
        builds = {}
        for root, project in self.projects.items():
            build = project.build("//:program")
            self.assert_origin(root, build, "build")
            self.assertEqual(build.command.returncode, 0)
            self.assertEqual(build.executable, root / "bazel-out/k8/bin/program")
            self.assertEqual(build.outputs, (build.executable,))
            builds[root] = build

        for root, project in self.projects.items():
            test = project.test("//native:checks")
            self.assert_origin(root, test, "test")
            self.assertEqual(test.configuration, root.name)
            self.assertEqual(test.status, "failed" if root.name == "red" else "passed")

        for root, project in self.projects.items():
            report = project.check("//invalid:invalid")
            self.assert_origin(root, report, "build")
            self.assertEqual(report.command.returncode, 1)
            self.assertEqual(report.outputs, ())
            (error,) = report.compiler_diagnostics
            self.assertEqual(error.path, str(root / "invalid/src/main.rt"))
            self.assertEqual(
                (error.severity, error.code, error.line, error.column),
                ("error", None, 1, 18),
            )

        # Both programs must still refer to their own outputs after all six calls.
        for root, build in builds.items():
            if build.program is None:
                self.fail(str(build.diagnostics))
            self.assertEqual(build.program.run(timeout=5).stdout, root.name + "\n")
            self.assertEqual(Path.cwd(), self.cwd)

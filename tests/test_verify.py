import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from pyrattl import Program
from pyrattl.build import BuildResult
from pyrattl.project import CommandResult, Project
from pyrattl.proof import proof_report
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
                patch("pyrattl.verify.build", return_value=result) as build,
                patch("pyrattl.verify.proof_report", wraps=proof_report) as assess,
            ):
                report = verify(project, target)

            build.assert_called_once_with(project, target)
            assess.assert_called_once_with(
                command=command,
                target=target,
                invocation=invocation,
                outputs=outputs,
                events=result.events,
                build_diagnostics=(),
            )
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

            self.assertEqual(report.verdict, "failed")
            self.assertEqual(report.command.argv[0], str(bazel))
            self.assertIn("build", report.command.argv)
            self.assertIn("//:app", report.command.argv)
            self.assertEqual(report.command.returncode, 1)
            self.assertEqual(report.command.stderr, b"build failed")

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import pyrattl
from pyrattl import run, run_json


class PublicApiTests(unittest.TestCase):
    """Keep checkout-only imports local so the bridge tests also run on 0.0.1."""

    def test_checkout_exports(self) -> None:
        from pyrattl import Project
        from pyrattl.project import Project as WorkspaceProject

        self.assertCountEqual(
            pyrattl.__all__,
            [
                "run",
                "run_bytes",
                "run_json",
                "Program",
                "Project",
                "OutputLimitExceeded",
            ],
        )
        self.assertIs(Project, WorkspaceProject)

    def test_binary_echo_and_limit_through_both_entry_points(self) -> None:
        from pyrattl import OutputLimitExceeded, Program, run_bytes

        args = (
            sys.executable,
            "-I",
            "-c",
            "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())",
        )
        data = bytes(range(256))
        program = Program(*args, timeout=5, stdout_limit=len(data) - 1)
        with self.assertRaises(OutputLimitExceeded) as caught:
            program.run_bytes(input=data, check=False)
        self.assertEqual(caught.exception.stream, "stdout")
        self.assertEqual(caught.exception.limit, len(data) - 1)

        direct = run_bytes(*args, input=data, timeout=5, stdout_limit=len(data))
        self.assertEqual(direct.stdout, data)
        self.assertEqual(
            program.run_bytes(input=data, stdout_limit=len(data)).stdout, data
        )

    def test_successful_tool_output_cannot_certify_a_build(self) -> None:
        from pyrattl import Project
        from pyrattl.proof import proof_report

        project = Project(Path.cwd(), bazel=sys.executable, timeout=5)
        command = project.invoke("bazel", "-I", "-c", "print('verified')")
        command.check_returncode()
        self.assertEqual(command.stdout.strip(), b"verified")
        report = proof_report(
            command=command, target="//:example", invocation="fixture"
        )
        self.assertEqual(report.verdict, "indeterminate")
        self.assertIsNone(report.assumptions)


class RunTests(unittest.TestCase):
    def test_relative_path_and_utf8_streams(self):
        executable = Path(sys.executable)
        script = (
            "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); "
            "sys.stderr.write('警告')"
        )
        args = ("-X", "utf8", "-c", script)
        if executable.drive != Path.cwd().drive:
            self.skipTest("Cannot express a relative path across drives")
        executable = Path(os.path.relpath(executable))
        result = run(executable, *args, input="雪\ncafé")

        self.assertIsInstance(result, subprocess.CompletedProcess)
        self.assertEqual(result.args, [os.path.abspath(sys.executable), *args])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "雪\ncafé")
        self.assertEqual(result.stderr, "警告")

    def test_default_stdin_does_not_inherit_callers_input(self):
        # Supply readable stdin to the caller even when the test runner has none.
        caller = """
import sys
from pyrattl import run
child = run(sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))")
print(child.stdout, end="")
"""
        result = subprocess.run(
            [sys.executable, "-c", caller],
            env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
            input="private",
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
        )
        self.assertEqual(result.stdout, "''\n")

    def test_nonzero_exit_preserves_both_streams_with_either_check_mode(self):
        script = "import sys; print('partial'); sys.stderr.write('error'); sys.exit(7)"
        args = (sys.executable, "-c", script)
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            run(*args)
        for result in (caught.exception, run(*args, check=False)):
            with self.subTest(result=type(result).__name__):
                self.assertEqual(result.returncode, 7)
                self.assertEqual(result.stdout, "partial\n")
                self.assertEqual(result.stderr, "error")

    def test_invalid_utf8_raises(self):
        with self.assertRaises(UnicodeDecodeError):
            run(sys.executable, "-c", r"import sys; sys.stdout.buffer.write(b'\xff')")


class RunJsonTests(unittest.TestCase):
    def test_single_utf8_line_and_separate_arguments(self):
        script = """
import json, sys
print("diagnostic", file=sys.stderr)
print(json.dumps([sys.stdin.read(), sys.argv[1:]]))
"""
        payload = {"message": "雪\nhello"}
        args = ["two words", "", "$HOME"]
        request, received = run_json(
            Path(sys.executable), payload, "-X", "utf8", "-c", script, *args
        )
        self.assertEqual(request.count("\n"), 1)
        self.assertTrue(request.endswith("\n"))
        self.assertIn("雪", request)
        self.assertEqual(json.loads(request), payload)
        self.assertEqual(received, args)

    def test_multiline_response_without_final_newline(self):
        result = run_json(
            sys.executable, None, "-c", r"print('[\ntrue, null\n]', end='')"
        )
        self.assertEqual(result, [True, None])

    def test_invalid_payload_fails_before_launch(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                run_json("./missing-rattle-binary", [value])
        with self.assertRaises(TypeError):
            run_json("./missing-rattle-binary", object())

    def test_empty_or_multiple_documents_raise(self):
        for output in ("", "1\n2"):
            with self.subTest(output=output), self.assertRaises(json.JSONDecodeError):
                run_json(sys.executable, {}, "-c", f"print({output!r}, end='')")

    def test_nonzero_exit_takes_precedence_over_invalid_json(self):
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            run_json(
                sys.executable, {}, "-c", "import sys; print('oops'); sys.exit('bad')"
            )
        self.assertEqual(caught.exception.returncode, 1)
        self.assertEqual(caught.exception.stdout, "oops\n")
        self.assertEqual(caught.exception.stderr, "bad\n")

    def test_timeout_propagates(self):
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            run_json(
                sys.executable, {}, "-c", "import time; time.sleep(10)", timeout=0.1
            )
        self.assertEqual(caught.exception.timeout, 0.1)

import os
import subprocess
import sys
import unittest
from typing import Any
from unittest.mock import patch

from pyrattl import OutputLimitExceeded, Program, run, run_bytes, run_json

PYTHON = (sys.executable, "-I", "-S", "-c")


class CaptureTests(unittest.TestCase):
    def test_large_finite_timeout(self):
        for limit in (None, 10):
            with self.subTest(limit=limit):
                result = run_bytes(
                    *PYTHON, "print(1)", timeout=2_592_000, stdout_limit=limit
                )
                self.assertEqual(result.stdout, b"1\n")

    def test_wait_slices_keep_the_original_deadline(self):
        script = (
            "import os,time; time.sleep(.05); os.close(1); os.close(2); time.sleep(.05)"
        )
        with patch("pyrattl._capture._MAX_WAIT", 0.01):
            self.assertEqual(run(*PYTHON, script, timeout=5).returncode, 0)

    def test_invalid_limits_never_launch(self):
        with patch.object(subprocess, "Popen") as launch:
            for value, error in (
                (True, TypeError),
                (1.5, TypeError),
                ("1", TypeError),
                (-1, ValueError),
            ):
                invalid: Any = value
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        Program(*PYTHON, stdout_limit=invalid)
                    with self.assertRaises(error):
                        run(*PYTHON, stderr_limit=invalid)
                    with self.assertRaises(error):
                        run_bytes(*PYTHON, stdout_limit=invalid)
                    with self.assertRaises(error):
                        run_json(sys.executable, {}, stderr_limit=invalid)
                    with self.assertRaises(error):
                        Program(*PYTHON).run_json({}, stdout_limit=invalid)
            launch.assert_not_called()

    def test_binary_exact_and_one_over(self):
        script = r"import os; os.write(1,b'\xff\x00'); os.write(2,b'err')"
        result = run_bytes(*PYTHON, script, stdout_limit=2, stderr_limit=3)
        self.assertEqual((result.stdout, result.stderr), (b"\xff\x00", b"err"))
        for stream, limit in (("stdout", 1), ("stderr", 2)):
            with (
                self.subTest(stream=stream),
                self.assertRaises(OutputLimitExceeded) as caught,
            ):
                run_bytes(
                    *PYTHON,
                    script,
                    check=False,
                    stdout_limit=limit if stream == "stdout" else None,
                    stderr_limit=limit if stream == "stderr" else None,
                )
            self.assertEqual(caught.exception.stream, stream)
            self.assertEqual(caught.exception.limit, limit)
            self.assertIn(stream, str(caught.exception))
            self.assertEqual(caught.exception.args, (stream, limit))

    def test_text_counts_before_decoding_and_newline_conversion(self):
        echo = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
        self.assertEqual(run(*PYTHON, echo, input="雪", stdout_limit=3).stdout, "雪")
        with self.assertRaises(OutputLimitExceeded):
            run(*PYTHON, echo, input="雪", stdout_limit=2)
        script = r"import os; os.write(1,b'\r\n\r')"
        self.assertEqual(run(*PYTHON, script, stdout_limit=3).stdout, "\n\n")
        with self.assertRaises(OutputLimitExceeded):
            run(*PYTHON, script, stdout_limit=2)
        with self.assertRaises(UnicodeDecodeError):
            run(*PYTHON, r"import os; os.write(2,b'\xff')", stderr_limit=1)

    def test_json_never_parses_a_valid_prefix(self):
        with patch("json.loads") as parse:
            with self.assertRaises(OutputLimitExceeded):
                run_json(
                    sys.executable, {}, "-c", "print('true!',end='')", stdout_limit=4
                )
            parse.assert_not_called()

    def test_program_defaults_zero_and_independent_overrides(self):
        program = Program(
            *PYTHON,
            "import os; os.write(1,b'1'); os.write(2,b'x')",
            stdout_limit=0,
            stderr_limit=1,
        )
        with self.assertRaises(OutputLimitExceeded):
            program.run()
        self.assertEqual(program.run_json(None, stdout_limit=1), 1)
        with self.assertRaises(OutputLimitExceeded) as caught:
            program.run_bytes(stdout_limit=1, stderr_limit=0)
        self.assertEqual(caught.exception.stream, "stderr")
        with self.assertRaises(OutputLimitExceeded):
            program.run_json(None)
        self.assertEqual(
            run(*PYTHON, "pass", stdout_limit=0, stderr_limit=0).stdout, ""
        )

    def test_nonzero_exit(self):
        program = Program(
            *PYTHON, "import sys; sys.stdout.write('ok'); sys.exit(7)", stderr_limit=0
        )
        self.assertEqual(program.run_bytes(check=False).returncode, 7)
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            program.run()
        self.assertEqual(caught.exception.stdout, "ok")
        self.assertEqual(caught.exception.returncode, 7)

    def test_concurrent_streams_and_large_input(self):
        script = """
import sys, threading
writer = threading.Thread(target=sys.stderr.buffer.write, args=(b'e'*262144,))
writer.start()
sys.stdout.buffer.write(b'o'*262144)
writer.join()
sys.stdout.buffer.write(sys.stdin.buffer.read())
"""
        data = b"i" * 262144
        program = Program(
            *PYTHON,
            script,
            stdout_limit=2 * len(data),
            stderr_limit=len(data),
            timeout=5,
        )
        result = program.run_bytes(input=data)
        self.assertEqual(result.stdout, b"o" * len(data) + data)
        self.assertEqual(result.stderr, b"e" * len(data))
        with self.assertRaises(OutputLimitExceeded) as caught:
            program.run_bytes(input=data, stderr_limit=len(data) - 1)
        self.assertEqual(caught.exception.stream, "stderr")

    def test_repeated_failures_reap_and_close_even_with_blocked_input(self):
        popen = subprocess.Popen
        children: list[subprocess.Popen[Any]] = []

        def record(*args: Any, **kwargs: Any) -> subprocess.Popen[Any]:
            child = popen(*args, **kwargs)
            children.append(child)
            self.addCleanup(child.wait, timeout=5)
            self.addCleanup(child.kill)
            return child

        with patch.object(subprocess, "Popen", record):
            for _ in range(3):
                for fd in (1, 2):
                    script = f"import os,time; os.write({fd}, b'xx'); time.sleep(10)"
                    with self.assertRaises(OutputLimitExceeded):
                        run_bytes(
                            *PYTHON,
                            script,
                            input=b"i" * 262144,
                            stdout_limit=1,
                            stderr_limit=1,
                            timeout=5,
                        )
                with self.assertRaises(subprocess.TimeoutExpired) as caught:
                    run(
                        *PYTHON,
                        "import time; time.sleep(10)",
                        timeout=0.1,
                        stdout_limit=0,
                        input="i" * 262144,
                    )
                self.assertEqual(caught.exception.timeout, 0.1)
        self.assertEqual(len(children), 9)
        for child in children:
            self.assertIsNotNone(child.returncode)
            for pipe in (child.stdin, child.stdout, child.stderr):
                assert pipe is not None
                self.assertTrue(pipe.closed)
            if os.name == "posix":
                with self.assertRaises(ChildProcessError):
                    os.waitpid(child.pid, os.WNOHANG)

    def test_timeout_after_output_pipes_close(self):
        script = "import os,time; os.close(1); os.close(2); time.sleep(10)"
        with self.assertRaises(subprocess.TimeoutExpired):
            run(*PYTHON, script, timeout=0.2, stderr_limit=0)

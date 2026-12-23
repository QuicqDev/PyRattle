import asyncio
import subprocess
import sys
import unittest
from fractions import Fraction
from typing import Any, cast
from unittest.mock import patch

from pyrattl import Program, asyncio_bridge, run, run_bytes, run_json

INVALID_FOR_ALL: tuple[tuple[Any, type[Exception]], ...] = (
    ("5", TypeError),
    (1j, TypeError),
    (10**400, ValueError),
    (float("nan"), ValueError),
    (float("inf"), ValueError),
    (float("-inf"), ValueError),
)


STRICT_INVALID_TIMEOUTS: tuple[tuple[Any, type[Exception]], ...] = INVALID_FOR_ALL + (
    (True, TypeError),
    (Fraction(1), TypeError),
    (-1, ValueError),
)


class ExecutionValidationTests(unittest.TestCase):
    @patch("subprocess.Popen")
    def test_input_before_launch(self, launch):
        program = Program("unused")
        for limit in (None, 10):
            for data in (b"", b"x"):
                with self.assertRaisesRegex(TypeError, "str.*run_bytes"):
                    program.run(input=cast(Any, data), stdout_limit=limit)
            for data in ("", "x"):
                with self.assertRaisesRegex(TypeError, "bytes.*use run "):
                    program.run_bytes(input=cast(Any, data), stderr_limit=limit)
        launch.assert_not_called()

    @patch("subprocess.Popen")
    def test_timeout_before_launch(self, launch):
        program = Program("unused", timeout=1)
        for value, error in STRICT_INVALID_TIMEOUTS:
            with self.subTest(timeout=value):
                with self.assertRaisesRegex(error, "timeout"):
                    Program("unused", timeout=value)
                for limit in (None, 10):
                    with self.assertRaisesRegex(error, "timeout"):
                        program.run(timeout=value, stdout_limit=limit)
                    with self.assertRaisesRegex(error, "timeout"):
                        run_bytes("unused", timeout=value, stdout_limit=limit)
                    with self.assertRaisesRegex(error, "timeout"):
                        program.run_json({}, timeout=value, stdout_limit=limit)
        for value, error in INVALID_FOR_ALL:
            for limit in (None, 10):
                with self.assertRaisesRegex(error, "timeout"):
                    run("unused", timeout=value, stdout_limit=limit)
                with self.assertRaisesRegex(error, "timeout"):
                    run_json("unused", {}, timeout=value, stdout_limit=limit)
        launch.assert_not_called()

    def test_published_timeouts(self):
        echo = (sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())")
        for limit in (None, 10):
            for value in (True, Fraction(3, 2), 2.0):
                with self.subTest(timeout=value, limit=limit):
                    self.assertEqual(
                        run(*echo, input="x", timeout=value, stdout_limit=limit).stdout,
                        "x",
                    )
                    self.assertEqual(
                        run_json(
                            echo[0], {}, *echo[1:], timeout=value, stdout_limit=limit
                        ),
                        {},
                    )
            for deadline in (False, 0, -1, -0.25, Fraction(-1, 2)):
                with self.subTest(timeout=deadline, limit=limit):
                    with self.assertRaises(subprocess.TimeoutExpired) as text:
                        run(*echo, input="x", timeout=deadline, stdout_limit=limit)
                    with self.assertRaises(subprocess.TimeoutExpired) as json:
                        run_json(
                            echo[0], {}, *echo[1:], timeout=deadline, stdout_limit=limit
                        )
                    for error in (text.exception, json.exception):
                        self.assertEqual(error.timeout, deadline)
                        self.assertIs(type(error.timeout), type(deadline))

    def test_none_inherits_zero_timeout(self):
        program = Program(sys.executable, "-c", "import time; time.sleep(1)", timeout=0)
        with self.assertRaises(subprocess.TimeoutExpired):
            program.run(timeout=None)

    def test_newlines_on_both_streams(self):
        data = b"a\r\nb\rc\n"
        script = f"import sys; sys.stdout.buffer.write({data!r}); sys.stderr.buffer.write({data!r})"
        program = Program(sys.executable, "-c", script)
        for limit in (None, len(data)):
            text = program.run(stdout_limit=limit)
            binary = program.run_bytes(stdout_limit=limit)
            self.assertEqual((text.stdout, text.stderr), ("a\nb\nc\n",) * 2)
            self.assertEqual((binary.stdout, binary.stderr), (data,) * 2)


class AsyncValidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_arguments_before_launch(self):
        with patch.object(asyncio.get_running_loop(), "subprocess_exec") as launch:
            for limit in (None, 10):
                with self.assertRaisesRegex(TypeError, "str.*run_bytes"):
                    await asyncio_bridge.run(
                        "unused", input=cast(Any, b"x"), stdout_limit=limit
                    )
                with self.assertRaisesRegex(TypeError, "bytes.*use run "):
                    await asyncio_bridge.run_bytes(
                        "unused", input=cast(Any, ""), stdout_limit=limit
                    )
                for value, error in STRICT_INVALID_TIMEOUTS:
                    with (
                        self.subTest(timeout=value, limit=limit),
                        self.assertRaisesRegex(error, "timeout"),
                    ):
                        await asyncio_bridge.run_json(
                            "unused", {}, timeout=value, stdout_limit=limit
                        )
            launch.assert_not_called()

import asyncio
import subprocess
import sys
import unittest
from typing import Any, cast
from unittest.mock import patch

from pyrattl import Program, asyncio_bridge, run, run_bytes

INVALID_TIMEOUTS: tuple[tuple[Any, type[Exception]], ...] = (
    ("5", TypeError),
    (True, TypeError),
    (-1, ValueError),
    (10**400, ValueError),
    (float("nan"), ValueError),
    (float("inf"), ValueError),
    (float("-inf"), ValueError),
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
        for value, error in INVALID_TIMEOUTS:
            with self.subTest(timeout=value):
                with self.assertRaisesRegex(error, "timeout"):
                    Program("unused", timeout=value)
                for limit in (None, 10):
                    with self.assertRaisesRegex(error, "timeout"):
                        run("unused", timeout=value, stdout_limit=limit)
                    with self.assertRaisesRegex(error, "timeout"):
                        run_bytes("unused", timeout=value, stdout_limit=limit)
                    with self.assertRaisesRegex(error, "timeout"):
                        program.run_json({}, timeout=value, stdout_limit=limit)
        launch.assert_not_called()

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
                for value, error in INVALID_TIMEOUTS:
                    with (
                        self.subTest(timeout=value, limit=limit),
                        self.assertRaisesRegex(error, "timeout"),
                    ):
                        await asyncio_bridge.run_json(
                            "unused", {}, timeout=value, stdout_limit=limit
                        )
            launch.assert_not_called()

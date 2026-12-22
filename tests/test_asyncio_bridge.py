import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pyrattl import OutputLimitExceeded
from pyrattl.asyncio_bridge import run, run_bytes, run_json


class AsyncBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_text_and_process_options(self) -> None:
        script = """
import os, sys
assert sys.stdin.read() == ''
print(os.environ['VALUE'], sys.argv[1])
sys.stderr.buffer.write(b'one\\rtwo\\r\\n')
open('marker', 'w').close()
sys.exit(7)
"""
        with tempfile.TemporaryDirectory() as directory:
            result = await run(
                Path(sys.executable),
                "-X",
                "utf8",
                "-c",
                script,
                "$two words",
                cwd=directory,
                env={**os.environ, "VALUE": "雪"},
                check=False,
            )
            self.assertTrue((Path(directory) / "marker").exists())
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout, "雪 $two words\n")
        self.assertEqual(result.stderr, "one\ntwo\n")
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            await run(sys.executable, "-c", "print('failed'); raise SystemExit(3)")
        self.assertEqual(caught.exception.stdout, "failed\n")

    async def test_full_duplex_binary(self) -> None:
        data = b"\xff\x00" * 150000
        script = """
import sys
sys.stderr.buffer.write(b'x' * 300000)
sys.stdout.buffer.write(sys.stdin.buffer.read())
"""
        result = await run_bytes(
            sys.executable,
            "-c",
            script,
            input=data,
            stdout_limit=len(data),
            stderr_limit=300000,
            timeout=5,
        )
        self.assertEqual(result.stdout, data)
        self.assertEqual(result.stderr, b"x" * 300000)

    async def test_json(self) -> None:
        script = "import json,sys; print(json.dumps(sys.stdin.read()))"
        line = await run_json(sys.executable, ["雪"], "-X", "utf8", "-c", script)
        self.assertEqual(line, '["雪"]\n')
        with self.assertRaises(ValueError):
            await run_json("missing", float("nan"))
        with self.assertRaises(json.JSONDecodeError):
            await run_json(sys.executable, None, "-c", "print('oops')")

    async def test_errors(self) -> None:
        with self.assertRaises(ValueError):
            await run("missing", stdout_limit=-1)
        with self.assertRaises(FileNotFoundError):
            await run("missing")
        with self.assertRaises(UnicodeDecodeError):
            await run(
                sys.executable, "-c", r"import sys; sys.stdout.buffer.write(b'\xff')"
            )

    def assert_reaped(self, pid: int) -> None:
        if os.name == "posix":
            with self.assertRaises(ChildProcessError):
                os.waitpid(pid, os.WNOHANG)
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    async def test_cancel_with_blocked_stdin(self) -> None:
        script = """
import os, pathlib, sys, time
pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(30)
"""
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "pid"
            task = asyncio.create_task(
                run_bytes(
                    sys.executable,
                    "-c",
                    script,
                    str(marker),
                    input=b"x" * 500000,
                    timeout=10,
                )
            )
            try:
                for _ in range(500):
                    if marker.exists() and marker.stat().st_size:
                        break
                    await asyncio.sleep(0.01)
                pid = int(marker.read_text())
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await asyncio.wait_for(task, 5)
            self.assert_reaped(pid)

    async def test_cancel_during_launch(self) -> None:
        loop = asyncio.get_running_loop()
        original = loop.subprocess_exec
        started = asyncio.Event()
        release = asyncio.Event()
        children: list[asyncio.SubprocessTransport] = []

        async def delayed(
            factory: Callable[[], asyncio.SubprocessProtocol], *args: str, **kwargs: Any
        ) -> tuple[asyncio.SubprocessTransport, asyncio.SubprocessProtocol]:
            child, protocol = await original(factory, *args, **kwargs)
            children.append(child)
            started.set()
            await release.wait()
            return child, protocol

        with patch.object(loop, "subprocess_exec", delayed):
            task = asyncio.create_task(
                run(sys.executable, "-c", "import time; time.sleep(30)")
            )
            try:
                await asyncio.wait_for(started.wait(), 5)
                task.cancel()
                await asyncio.sleep(0)
                task.cancel()
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, 5)
        self.assertIsNotNone(children[0].get_returncode())
        self.assert_reaped(children[0].get_pid())

    async def test_timeout_preserves_bytes_and_reaps(self) -> None:
        script = """
import os, sys, time
print(os.getpid(), flush=True)
print('error', file=sys.stderr, flush=True)
time.sleep(30)
"""
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            await run(sys.executable, "-c", script, timeout=1)
        self.assertEqual(caught.exception.timeout, 1)
        self.assertEqual(caught.exception.stderr, b"error" + os.linesep.encode())
        output = caught.exception.stdout
        assert isinstance(output, bytes)
        self.assert_reaped(int(output))

    async def test_overflow_reaps_before_exit(self) -> None:
        script = """
import os, pathlib, sys, time
pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))
sys.stderr.buffer.write(b'xx')
sys.stderr.flush()
time.sleep(30)
"""
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "pid"
            with self.assertRaises(OutputLimitExceeded) as caught:
                await run(
                    sys.executable, "-c", script, str(marker), stderr_limit=1, timeout=5
                )
            self.assertEqual(caught.exception.stream, "stderr")
            self.assertEqual(caught.exception.limit, 1)
            self.assert_reaped(int(marker.read_text()))

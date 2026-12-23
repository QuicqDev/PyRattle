"""Cancellable one-shot execution of local programs with asyncio."""

import asyncio
import json
import os
import subprocess
from collections.abc import Mapping
from typing import Any

from . import _capture
from ._capture import OutputLimitExceeded

__all__ = ["run", "run_bytes", "run_json"]


class _Capture(asyncio.SubprocessProtocol):
    """Keep pipe completion separate from exit (descendants can inherit pipes)."""

    def __init__(self, stdout_limit: int | None, stderr_limit: int | None) -> None:
        loop = asyncio.get_running_loop()
        self.exited: asyncio.Future[None] = loop.create_future()
        self.done: asyncio.Future[Exception | None] = loop.create_future()
        self.stdout = bytearray()
        self.stderr = bytearray()
        self.streams = {
            1: ("stdout", self.stdout, stdout_limit),
            2: ("stderr", self.stderr, stderr_limit),
        }

    def pipe_data_received(self, fd: int, data: bytes) -> None:
        if self.done.done():
            return
        name, output, limit = self.streams[fd]
        if limit is not None and len(output) + len(data) > limit:
            self.done.set_result(OutputLimitExceeded(name, limit))
        else:
            output.extend(data)

    def pipe_connection_lost(self, fd: int, exc: Exception | None) -> None:
        if fd == 0 and isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return  # The child may exit without consuming all of stdin.
        if exc is not None and not self.done.done():
            self.done.set_result(exc)

    def process_exited(self) -> None:
        self.exited.set_result(None)

    def connection_lost(self, exc: Exception | None) -> None:
        if not self.done.done():
            self.done.set_result(exc)


async def _stop(transport: asyncio.SubprocessTransport, capture: _Capture) -> None:
    if transport.get_returncode() is None:
        try:
            transport.kill()
        except ProcessLookupError:
            pass
    # Closing a running subprocess transport can send a second kill. Abort
    # pending writes explicitly so inherited stdin cannot keep them alive.
    stdin = transport.get_pipe_transport(0)
    if isinstance(stdin, asyncio.WriteTransport) and stdin.get_write_buffer_size():
        stdin.abort()
    await capture.exited
    transport.close()


async def run_bytes(
    executable: str | os.PathLike[str],
    *args: str,
    input: bytes | None = None,
    timeout: float | None = None,
    stdout_limit: int | None = None,
    stderr_limit: int | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    """Capture binary streams and reap the direct child before returning or raising."""
    _capture.validate_binary_input(input)
    _capture.validate_timeout(timeout)
    _capture.validate_limits(stdout_limit, stderr_limit)
    command = [os.path.abspath(executable), *args]
    capture = _Capture(stdout_limit, stderr_limit)
    loop = asyncio.get_running_loop()
    launch = asyncio.ensure_future(
        loop.subprocess_exec(
            lambda: capture,
            *command,
            stdin=subprocess.PIPE if input else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env=env,
        )
    )
    try:
        # Keep ownership even if cancellation arrives during pipe setup.
        transport, _ = await asyncio.shield(launch)
        if input:
            stdin = transport.get_pipe_transport(0)
            assert isinstance(stdin, asyncio.WriteTransport)
            stdin.write(input)
            stdin.close()
        completed, _ = await asyncio.wait({capture.done}, timeout=timeout)
        if not completed:
            assert timeout is not None
            raise subprocess.TimeoutExpired(
                command,
                timeout,
                bytes(capture.stdout) or None,
                bytes(capture.stderr) or None,
            )
        error = capture.done.result()
        if error is not None:
            raise error
        code = transport.get_returncode()
        assert code is not None
    finally:
        # Repeated cancellation must not interrupt launch or reaping.
        async def cleanup() -> None:
            await asyncio.wait({launch})
            if not launch.cancelled() and launch.exception() is None:
                child, _ = launch.result()
                await _stop(child, capture)

        closing = asyncio.create_task(cleanup())
        cancelled = None
        while not closing.done():
            try:
                await asyncio.shield(closing)
            except asyncio.CancelledError as exc:
                cancelled = exc
        closing.result()
        if cancelled is not None:
            raise cancelled

    result = subprocess.CompletedProcess(
        command, code, bytes(capture.stdout), bytes(capture.stderr)
    )
    if check:
        result.check_returncode()
    return result


async def run(
    executable: str | os.PathLike[str],
    *args: str,
    input: str | None = None,
    timeout: float | None = None,
    stdout_limit: int | None = None,
    stderr_limit: int | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Exchange UTF-8 text with universal newline decoding."""
    _capture.validate_text_input(input)
    raw = await run_bytes(
        executable,
        *args,
        input=input.replace("\n", os.linesep).encode("utf-8")
        if input is not None
        else None,
        timeout=timeout,
        stdout_limit=stdout_limit,
        stderr_limit=stderr_limit,
        cwd=cwd,
        env=env,
        check=False,
    )

    def decode(data: bytes) -> str:
        return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")

    result = subprocess.CompletedProcess(
        raw.args, raw.returncode, decode(raw.stdout), decode(raw.stderr)
    )
    if check:
        result.check_returncode()
    return result


async def run_json(
    executable: str | os.PathLike[str],
    payload: Any,
    *args: str,
    timeout: float | None = None,
    stdout_limit: int | None = None,
    stderr_limit: int | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
) -> Any:
    """Send one JSON line and decode one JSON document after successful exit."""
    request = json.dumps(payload, allow_nan=False, ensure_ascii=False)
    result = await run(
        executable,
        *args,
        input=request + "\n",
        timeout=timeout,
        stdout_limit=stdout_limit,
        stderr_limit=stderr_limit,
        cwd=cwd,
        env=env,
    )
    return json.loads(result.stdout)

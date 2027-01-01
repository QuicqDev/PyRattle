"""Bounded binary communication for synchronous calls."""

import os
import selectors
import subprocess
import sys
import time
from collections.abc import Mapping
from fractions import Fraction
from typing import IO, cast

# Stay below platform millisecond and thread wait limits.
_MAX_WAIT = 86400.0


class OutputLimitExceeded(subprocess.SubprocessError):
    """A child emitted more than the configured byte limit on one stream."""

    def __init__(self, stream: str, limit: int) -> None:
        self.stream = stream
        self.limit = limit
        super().__init__(stream, limit)

    def __str__(self) -> str:
        return f"{self.stream} exceeded its {self.limit}-byte limit"


def validate_text_input(data: str | None) -> None:
    if data is not None and not isinstance(data, str):
        raise TypeError("input must be str or None; use run_bytes for bytes")


def validate_binary_input(data: bytes | None) -> None:
    if data is not None and not isinstance(data, bytes):
        raise TypeError("input must be bytes or None; use run for text")


def text_timeout(timeout: float | Fraction | None) -> float | None:
    """Keep the original subprocess deadline and TimeoutExpired.timeout value."""
    if timeout is None:
        return None
    if not isinstance(timeout, (int, float, Fraction)):
        raise TypeError("timeout must be a number or None")
    if not -sys.float_info.max <= timeout <= sys.float_info.max:
        raise ValueError("timeout must be finite")
    # subprocess accepts Fraction at runtime despite its narrower annotation.
    return cast(float, timeout)


def validate_timeout(timeout: float | None) -> None:
    if timeout is None:
        return
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise TypeError("timeout must be a number or None")
    if not 0 <= timeout <= sys.float_info.max:
        raise ValueError("timeout must be finite and nonnegative")


def validate_limits(stdout_limit: int | None, stderr_limit: int | None) -> None:
    for name, limit in (("stdout_limit", stdout_limit), ("stderr_limit", stderr_limit)):
        if limit is None:
            continue
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise TypeError(f"{name} must be an integer or None")
        if limit < 0:
            raise ValueError(f"{name} must be nonnegative")


class _Output:
    def __init__(self, name: str, pipe: IO[bytes], limit: int | None):
        self.name = name
        self.pipe = pipe
        self.limit = limit
        self.data = bytearray()

    def read_chunk(self) -> bool:
        # Probe one byte past the boundary to distinguish exact fits from overflow.
        size = 65536
        if self.limit is not None:
            size = min(size, self.limit - len(self.data) + 1)
        chunk = os.read(self.pipe.fileno(), size)
        if self.limit is not None and len(self.data) + len(chunk) > self.limit:
            raise OutputLimitExceeded(self.name, self.limit)
        self.data.extend(chunk)
        return bool(chunk)


def _remaining(deadline: float | None) -> float | None:
    return (
        None
        if deadline is None
        else min(_MAX_WAIT, max(0, deadline - time.monotonic()))
    )


def _communicate(
    child: subprocess.Popen[bytes],
    data: bytes,
    outputs: tuple[_Output, _Output],
    deadline: float | None,
) -> None:
    import select

    pipe_buf = getattr(select, "PIPE_BUF", 512)
    pending = memoryview(data)
    with selectors.DefaultSelector() as selector:
        for output in outputs:
            selector.register(output.pipe, selectors.EVENT_READ, output)
        if child.stdin is not None:
            selector.register(child.stdin, selectors.EVENT_WRITE)
        while selector.get_map():
            remaining = _remaining(deadline)
            if remaining == 0:
                raise TimeoutError
            for key, _ in selector.select(remaining):
                if key.data is None:
                    # A writable pipe guarantees space for PIPE_BUF bytes.
                    assert child.stdin is not None
                    try:
                        count = os.write(key.fd, pending[:pipe_buf])
                        pending = pending[count:]
                        if pending:
                            continue
                    except BrokenPipeError:
                        pass
                    pipe = child.stdin
                else:
                    output: _Output = key.data
                    if output.read_chunk():
                        continue
                    pipe = output.pipe
                selector.unregister(key.fd)
                pipe.close()


def _communicate_windows(
    child: subprocess.Popen[bytes],
    data: bytes,
    outputs: tuple[_Output, _Output],
    deadline: float | None,
) -> None:
    # Windows selectors cannot monitor anonymous pipes. Use one worker per pipe.
    import errno
    from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
    from threading import Event

    stop = Event()

    def drain(output: _Output) -> None:
        while not stop.is_set() and output.read_chunk():
            pass

    def feed(pipe: IO[bytes]) -> None:
        with pipe:
            try:
                pending = memoryview(data)
                while pending and not stop.is_set():
                    pending = pending[os.write(pipe.fileno(), pending[:65536]) :]
            except OSError as exc:
                # Windows can also report EINVAL when the child closes stdin.
                if exc.errno not in (errno.EPIPE, errno.EINVAL):
                    raise

    with ThreadPoolExecutor(max_workers=3) as pool:
        try:
            jobs = [pool.submit(drain, output) for output in outputs]
            if child.stdin is not None:
                jobs.append(pool.submit(feed, child.stdin))
            while True:
                done, pending = wait(
                    jobs, timeout=_remaining(deadline), return_when=FIRST_EXCEPTION
                )
                for job in done:
                    job.result()
                if not pending:
                    break
                if _remaining(deadline) == 0:
                    raise TimeoutError
        except BaseException:
            stop.set()
            child.kill()  # Release blocked workers before joining them.
            raise


def capture(
    args: list[str],
    data: bytes | None,
    timeout: float | None,
    cwd: str | os.PathLike[str] | None,
    env: Mapping[str, str] | None,
    stdout_limit: int | None,
    stderr_limit: int | None,
) -> subprocess.CompletedProcess[bytes]:
    validate_limits(stdout_limit, stderr_limit)
    with subprocess.Popen(
        args,
        stdin=subprocess.PIPE if data else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        cwd=cwd,
        env=env,
    ) as child:
        try:
            deadline = None if timeout is None else time.monotonic() + timeout
            assert child.stdout is not None and child.stderr is not None
            stdout = _Output("stdout", child.stdout, stdout_limit)
            stderr = _Output("stderr", child.stderr, stderr_limit)
            communicate = _communicate_windows if os.name == "nt" else _communicate
            communicate(child, data or b"", (stdout, stderr), deadline)
            while True:
                try:
                    code = child.wait(timeout=_remaining(deadline))
                    break
                except subprocess.TimeoutExpired:
                    if _remaining(deadline) == 0:
                        raise
        except (TimeoutError, subprocess.TimeoutExpired):
            child.kill()
            if timeout is None:
                raise
            raise subprocess.TimeoutExpired(
                args, timeout, bytes(stdout.data) or None, bytes(stderr.data) or None
            ) from None
        except BaseException:
            child.kill()
            raise
    return subprocess.CompletedProcess(
        args, code, bytes(stdout.data), bytes(stderr.data)
    )

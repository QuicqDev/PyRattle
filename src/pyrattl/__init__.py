"""Python process bridge for compiled Rattle programs."""

import json
import os
import subprocess
from collections.abc import Mapping
from fractions import Fraction
from typing import TYPE_CHECKING, Any

from . import _capture
from ._capture import OutputLimitExceeded

if TYPE_CHECKING:
    from .project import Project
else:
    # Keep workspace dependencies out of bridge-only processes.
    def __getattr__(name: str) -> object:
        if name == "Project":
            from .project import Project

            globals()[name] = Project
            return Project
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | {"Project"})


__all__ = ["OutputLimitExceeded", "Program", "Project", "run", "run_bytes", "run_json"]


def run(
    executable: str | os.PathLike[str],
    *args: str,
    input: str | None = None,
    timeout: float | Fraction | None = None,
    stdout_limit: int | None = None,
    stderr_limit: int | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run a local binary with UTF-8 I/O. Relative paths are local to the caller."""
    _capture.validate_text_input(input)
    timeout = _capture.text_timeout(timeout)
    path = os.path.abspath(executable)
    if (
        stdout_limit is not None
        or stderr_limit is not None
        or (timeout is not None and timeout > _capture._MAX_WAIT)
    ):
        data = (
            input.replace("\n", os.linesep).encode("utf-8")
            if input is not None
            else None
        )
        raw = _capture.capture(
            [path, *args], data, timeout, cwd, env, stdout_limit, stderr_limit
        )

        def text(stream: bytes) -> str:
            return stream.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")

        result = subprocess.CompletedProcess(
            raw.args, raw.returncode, text(raw.stdout), text(raw.stderr)
        )
        if check:
            result.check_returncode()
        return result
    return subprocess.run(
        [path, *args],
        input=input,
        stdin=subprocess.DEVNULL if input is None else None,
        capture_output=True,
        encoding="utf-8",
        timeout=timeout,
        cwd=cwd,
        env=env,
        check=check,
    )


def run_bytes(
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
    """Run a local binary with binary I/O. Relative paths are local to the caller."""
    _capture.validate_binary_input(input)
    _capture.validate_timeout(timeout)
    path = os.path.abspath(executable)
    if (
        stdout_limit is not None
        or stderr_limit is not None
        or (timeout is not None and timeout > _capture._MAX_WAIT)
    ):
        result = _capture.capture(
            [path, *args], input, timeout, cwd, env, stdout_limit, stderr_limit
        )
        if check:
            result.check_returncode()
        return result
    return subprocess.run(
        [path, *args],
        input=input,
        stdin=subprocess.DEVNULL if input is None else None,
        capture_output=True,
        timeout=timeout,
        cwd=cwd,
        env=env,
        check=check,
    )


def run_json(
    executable: str | os.PathLike[str],
    payload: Any,
    *args: str,
    timeout: float | Fraction | None = None,
    stdout_limit: int | None = None,
    stderr_limit: int | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
) -> Any:
    """Send one JSON line and decode one JSON document from stdout."""
    request = json.dumps(payload, allow_nan=False, ensure_ascii=False)
    result = run(
        executable,
        *args,
        input=request + "\n",
        timeout=timeout,
        cwd=cwd,
        env=env,
        stdout_limit=stdout_limit,
        stderr_limit=stderr_limit,
    )
    return json.loads(result.stdout)


class Program:
    """Reuse an executable path, arguments, timeout and capture limits across fresh processes."""

    def __init__(
        self,
        executable: str | os.PathLike[str],
        *args: str,
        timeout: float | None = None,
        stdout_limit: int | None = None,
        stderr_limit: int | None = None,
    ) -> None:
        """Make the executable path absolute in the current directory now."""
        _capture.validate_timeout(timeout)
        _capture.validate_limits(stdout_limit, stderr_limit)
        self._executable = os.path.abspath(executable)
        self._args = args
        self._timeout = timeout
        self._stdout_limit = stdout_limit
        self._stderr_limit = stderr_limit

    def run(
        self,
        *args: str,
        input: str | None = None,
        timeout: float | None = None,
        stdout_limit: int | None = None,
        stderr_limit: int | None = None,
        cwd: str | os.PathLike[str] | None = None,
        env: Mapping[str, str] | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        """Run with UTF-8 I/O, appending arguments to the configured ones."""
        _capture.validate_timeout(timeout)
        return run(
            self._executable,
            *self._args,
            *args,
            input=input,
            timeout=self._timeout if timeout is None else timeout,
            stdout_limit=self._stdout_limit if stdout_limit is None else stdout_limit,
            stderr_limit=self._stderr_limit if stderr_limit is None else stderr_limit,
            cwd=cwd,
            env=env,
            check=check,
        )

    def run_bytes(
        self,
        *args: str,
        input: bytes | None = None,
        timeout: float | None = None,
        stdout_limit: int | None = None,
        stderr_limit: int | None = None,
        cwd: str | os.PathLike[str] | None = None,
        env: Mapping[str, str] | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        """Run with binary I/O, appending arguments to the configured ones."""
        return run_bytes(
            self._executable,
            *self._args,
            *args,
            input=input,
            timeout=self._timeout if timeout is None else timeout,
            stdout_limit=self._stdout_limit if stdout_limit is None else stdout_limit,
            stderr_limit=self._stderr_limit if stderr_limit is None else stderr_limit,
            cwd=cwd,
            env=env,
            check=check,
        )

    def run_json(
        self,
        payload: Any,
        *args: str,
        timeout: float | None = None,
        stdout_limit: int | None = None,
        stderr_limit: int | None = None,
        cwd: str | os.PathLike[str] | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Any:
        """Exchange JSON with a fresh process using the configured defaults."""
        _capture.validate_timeout(timeout)
        return run_json(
            self._executable,
            payload,
            *self._args,
            *args,
            timeout=self._timeout if timeout is None else timeout,
            stdout_limit=self._stdout_limit if stdout_limit is None else stdout_limit,
            stderr_limit=self._stderr_limit if stderr_limit is None else stderr_limit,
            cwd=cwd,
            env=env,
        )

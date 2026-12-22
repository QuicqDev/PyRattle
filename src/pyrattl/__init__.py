"""Python process bridge for compiled Rattle programs."""

import json
import os
import subprocess
from collections.abc import Mapping
from typing import Any

__all__ = ["Program", "run", "run_bytes", "run_json"]


def run(
    executable: str | os.PathLike[str],
    *args: str,
    input: str | None = None,
    timeout: float | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run a local binary with UTF-8 I/O. Relative paths are local to the caller."""
    path = os.path.abspath(executable)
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
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    """Run a local binary with binary I/O. Relative paths are local to the caller."""
    path = os.path.abspath(executable)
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
    timeout: float | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
) -> Any:
    """Send one JSON line and decode one JSON document from stdout."""
    request = json.dumps(payload, allow_nan=False, ensure_ascii=False)
    result = run(
        executable, *args, input=request + "\n", timeout=timeout, cwd=cwd, env=env
    )
    return json.loads(result.stdout)


class Program:
    """Reuse an executable path, arguments and timeout across fresh processes."""

    def __init__(
        self,
        executable: str | os.PathLike[str],
        *args: str,
        timeout: float | None = None,
    ) -> None:
        """Make the executable path absolute in the current directory now."""
        self._executable = os.path.abspath(executable)
        self._args = args
        self._timeout = timeout

    def run(
        self,
        *args: str,
        input: str | None = None,
        timeout: float | None = None,
        cwd: str | os.PathLike[str] | None = None,
        env: Mapping[str, str] | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        """Run with UTF-8 I/O, appending arguments to the configured ones."""
        return run(
            self._executable,
            *self._args,
            *args,
            input=input,
            timeout=self._timeout if timeout is None else timeout,
            cwd=cwd,
            env=env,
            check=check,
        )

    def run_bytes(
        self,
        *args: str,
        input: bytes | None = None,
        timeout: float | None = None,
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
            cwd=cwd,
            env=env,
            check=check,
        )

    def run_json(
        self,
        payload: Any,
        *args: str,
        timeout: float | None = None,
        cwd: str | os.PathLike[str] | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Any:
        """Exchange JSON with a fresh process using the configured defaults."""
        return run_json(
            self._executable,
            payload,
            *self._args,
            *args,
            timeout=self._timeout if timeout is None else timeout,
            cwd=cwd,
            env=env,
        )

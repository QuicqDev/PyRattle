"""Python process bridge for compiled Rattle programs."""

import json
import os
import subprocess
from typing import Any

__all__ = ["run", "run_json"]


def run(
    executable: str | os.PathLike[str],
    *args: str,
    input: str | None = None,
    timeout: float | None = None,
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
        check=check,
    )


def run_json(
    executable: str | os.PathLike[str],
    payload: Any,
    *args: str,
    timeout: float | None = None,
) -> Any:
    """Send one JSON line and decode one JSON document from stdout."""
    request = json.dumps(payload, allow_nan=False, ensure_ascii=False)
    result = run(executable, *args, input=request + "\n", timeout=timeout)
    return json.loads(result.stdout)

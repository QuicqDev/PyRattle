"""Opt-in discovery of local Rattle tools. See docs/toolchain.md."""

from __future__ import annotations

import os
import platform
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

__all__ = ["Tool", "Toolchain", "discover"]

_BAZEL_PIN = "9.3.1"
_VERSION = rb"([0-9]+\.[0-9]+\.[0-9]+)"
_BANNERS = {
    "antt": rb"antt " + _VERSION + rb" \(build ([!-~]+)\)",
    "bazel": rb"bazel " + _VERSION,
}


@dataclass(frozen=True)
class Tool:
    """One lookup result. A detected version does not establish compatibility."""

    path: Path | None
    status: Literal["missing", "unusable", "unknown", "detected", "unsupported"]
    detail: str
    version: str | None = None
    build: str | None = None


@dataclass(frozen=True)
class Toolchain:
    """Independent tool diagnostics and any known OS/architecture mismatch."""

    rattle: Tool
    antt: Tool
    bazel: Tool
    unsupported_host: str | None


def _probe(name: str, path: Path) -> Tool:
    try:
        # The bridge normalizes "..", which can change the target after a symlink.
        result = subprocess.run(
            [path, "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=5,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Tool(path, "unknown", "--version timed out after 5 seconds")
    except OSError as exc:
        return Tool(path, "unusable", str(exc))
    if result.returncode:
        return Tool(path, "unknown", f"--version exited with {result.returncode}")

    match = re.fullmatch(_BANNERS[name] + rb"(?:\r?\n)?", result.stdout)
    if not match:
        return Tool(path, "unknown", "Unrecognized --version output")
    version = match[1].decode("ascii")
    if name == "bazel" and version != _BAZEL_PIN:
        return Tool(path, "unsupported", f"Upstream pins Bazel {_BAZEL_PIN}", version)
    build = match[2].decode("ascii") if name == "antt" else None
    return Tool(path, "detected", "Reported by --version", version, build)


def _find(name: str, override: str | os.PathLike[str] | None, probe: bool) -> Tool:
    candidate = override if override is not None else shutil.which(name)
    if candidate is None:
        return Tool(None, "missing", f"No executable named {name} on PATH")
    path = Path(candidate).absolute()
    try:
        mode = path.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return Tool(path, "missing", "Path does not exist")
    except (OSError, ValueError) as exc:
        return Tool(path, "unusable", str(exc))
    if not stat.S_ISREG(mode) or not os.access(path, os.X_OK):
        return Tool(path, "unusable", "Expected an executable file")
    if name == "rattle":
        return Tool(path, "unknown", "No version flag in the pinned Rattle CLI")
    if not probe or override is None:
        return Tool(
            path, "unknown", "Probing requires an explicit path and probe_versions=True"
        )
    if name == "bazel" and any(
        p.stem.lower() == "bazelisk" for p in (path, path.resolve())
    ):
        return Tool(path, "unknown", "Bazelisk may download Bazel; supply native Bazel")
    return _probe(name, path)


def discover(
    *,
    rattle: str | os.PathLike[str] | None = None,
    antt: str | os.PathLike[str] | None = None,
    bazel: str | os.PathLike[str] | None = None,
    probe_versions: bool = False,
) -> Toolchain:
    """Locate tools without running them by default.

    With probe_versions=True, only explicitly supplied, trusted AnTT and
    native Bazel executables are queried. Do not supply download wrappers.
    """
    machine = platform.machine().lower()
    unsupported = None
    if sys.platform != "linux" or machine not in {"x86_64", "amd64"}:
        unsupported = f"Rattle requires x86-64 Linux, found {sys.platform} {machine}"
    return Toolchain(
        _find("rattle", rattle, probe_versions),
        _find("antt", antt, probe_versions),
        _find("bazel", bazel, probe_versions),
        unsupported,
    )

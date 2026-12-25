"""Explicit workspace and tool configuration for trusted local projects."""

from __future__ import annotations

import math
import os
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .build import BuildResult
    from .incremental import IncrementalResult
    from .proof import CorroborationSource, Mode, ProofProvenance, ProofReport
    from .testing import TestResult
else:
    # Resolve the public types only when a caller evaluates the annotations.
    # Importing the operation modules here would also import Project mid-definition.
    from importlib import import_module as _import_module  # noqa: F401 - used by ForwardRef
    from typing import ForwardRef as _ForwardRef
    from typing import Optional as _Optional

    def _deferred(module: str, name: str) -> _ForwardRef:
        return _ForwardRef(f"_import_module('pyrattl.{module}').{name}")

    BuildResult = _deferred("build", "BuildResult")
    IncrementalResult = _deferred("incremental", "IncrementalResult")
    Mode = _deferred("proof", "Mode")
    # Python 3.10 cannot apply | None directly to a ForwardRef.
    CorroborationSource = _Optional[  # noqa: UP045
        _deferred("proof", "CorroborationSource")
    ]
    ProofProvenance = _Optional[  # noqa: UP045
        _deferred("proof", "ProofProvenance")
    ]
    ProofReport = _deferred("proof", "ProofReport")
    TestResult = _deferred("testing", "TestResult")

__all__ = ["CommandResult", "Project", "validate_target"]

_Path = str | os.PathLike[str]
_COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*")


def validate_target(target: str) -> str:
    """Accept one explicit main-workspace label from a conservative Bazel subset."""
    package, separator, name = target.partition(":")
    if (
        not package.startswith("//")
        or not separator
        or (
            package != "//"
            and not all(_COMPONENT.fullmatch(part) for part in package[2:].split("/"))
        )
        or not _COMPONENT.fullmatch(name)
        or name in {"all", "all-targets"}
    ):
        raise ValueError(
            f"Expected a single //pkg:name or //:name target, got {target!r}"
        )
    return target


@dataclass(frozen=True)
class CommandResult:
    """Command metadata and unmodified output, including for failed commands."""

    argv: tuple[str, ...]
    cwd: Path
    returncode: int
    stdout: bytes
    stderr: bytes

    def check_returncode(self) -> None:
        """Raise CalledProcessError with both captured streams on failure."""
        if self.returncode:
            raise subprocess.CalledProcessError(
                self.returncode, self.argv, output=self.stdout, stderr=self.stderr
            )


class Project:
    """Run explicitly configured tools in one workspace without changing process cwd."""

    def __init__(
        self,
        root: _Path,
        *,
        bazel: _Path | None = None,
        rattle: _Path | None = None,
        timeout: float = 300.0,
    ) -> None:
        self.root: Path = Path(root).absolute()
        if not stat.S_ISDIR(self.root.stat().st_mode):
            raise NotADirectoryError(self.root)
        if isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        self.timeout: float = float(timeout)
        self.bazel: Path | None = self.root / bazel if bazel is not None else None
        self.rattle: Path | None = self.root / rattle if rattle is not None else None

    def build(self, target: str) -> BuildResult:
        """Build one Bazel target and collect its outputs."""
        from .build import build

        return build(self, target)

    def test(self, target: str) -> TestResult:
        """Run one test target and inspect its Bazel event report."""
        from .testing import test

        return test(self, target)

    def check(
        self,
        target: str,
        *,
        provenance: ProofProvenance | None = None,
        corroboration: CorroborationSource | None = None,
        requested_mode: Mode = "proved",
        allow_unproved: bool = False,
    ) -> ProofReport:
        """Request default proof checks and report the available evidence."""
        from .verify import verify

        if (
            provenance is None
            and corroboration is None
            and requested_mode == "proved"
            and allow_unproved is False
        ):
            return verify(self, target)
        return verify(
            self,
            target,
            provenance=provenance,
            corroboration=corroboration,
            requested_mode=requested_mode,
            allow_unproved=allow_unproved,
        )

    def check_incremental(
        self, target: str, *, prefix: str | None = None
    ) -> IncrementalResult:
        """Run a development trial without inferring a proof verdict."""
        from .incremental import check_incremental

        return check_incremental(self, target, prefix=prefix)

    def invoke(self, tool: Literal["bazel", "rattle"], *args: str) -> CommandResult:
        """Run trusted arguments verbatim. Nonzero exits are returned to the caller."""
        from . import run_bytes

        if tool not in ("bazel", "rattle"):
            raise ValueError(f"Unknown tool: {tool!r}")
        path = self.bazel if tool == "bazel" else self.rattle
        if path is None:
            raise ValueError(f"No explicit path configured for {tool}")
        # Preserve filesystem traversal and the executable alias.
        if ".." in path.parts:
            path = path.parent.resolve(strict=True) / path.name
        if not stat.S_ISREG(path.stat().st_mode) or not os.access(path, os.X_OK):
            raise PermissionError(f"Expected an executable file: {path}")
        result = run_bytes(
            path, *args, cwd=self.root, timeout=self.timeout, check=False
        )
        return CommandResult(
            (str(path), *args),
            self.root,
            result.returncode,
            result.stdout,
            result.stderr,
        )

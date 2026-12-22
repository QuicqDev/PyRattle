"""Run Rattle's incremental development trial without inferring a verdict."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .project import CommandResult, Project, validate_target

__all__ = ["IncrementalResult", "check_incremental"]

_PREFIX = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")


@dataclass(frozen=True)
class IncrementalResult:
    """One trial. An unknown match set is distinct from an explicit no-match."""

    target: str
    prefix: str | None
    command: CommandResult

    @property
    def matching_functions(self) -> tuple[str, ...] | None:
        """Return () for Rattle's no-match error. Trials omit positive listings."""
        if self.prefix is not None and self.command.returncode != 0:
            diagnostic = f"error: no function's name starts with `{self.prefix}`"
            if diagnostic.encode() in self.command.stderr.splitlines():
                return ()
        return None

    def matching_candidates(self, names: Iterable[str]) -> tuple[str, ...]:
        """Filter a caller's inventory of AnTT names, without asserting coverage."""
        return tuple(name for name in names if name.startswith(self.prefix or ""))


def check_incremental(
    project: Project, target: str, *, prefix: str | None = None
) -> IncrementalResult:
    """Run the base target's .dev trial, optionally selecting an AnTT name prefix."""
    target = validate_target(target)
    args = ["run", f"{target}.dev"]
    if prefix is not None:
        if not _PREFIX.fullmatch(prefix):
            raise ValueError("Expected a nonempty function name prefix")
        args.extend(("--", "--only", prefix))
    return IncrementalResult(target, prefix, project.invoke("bazel", *args))

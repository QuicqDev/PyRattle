"""Run Rattle's incremental development trial without inferring a verdict."""

from __future__ import annotations

import hashlib
import re
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import final

from .project import CommandResult, Project, validate_target

__all__ = [
    "IncrementalResult",
    "IncrementalTrials",
    "TrialComparison",
    "check_incremental",
]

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
    return _run_trial(project, validate_target(target), prefix)


def _run_trial(
    project: Project, target: str, prefix: str | None, state: Path | None = None
) -> IncrementalResult:
    args = ["run"]
    if state is not None:
        args.append(f"--run_env=RATTLE_DEV_STATE={state}")
    args.append(f"{target}.dev")
    if prefix is not None:
        if not _PREFIX.fullmatch(prefix):
            raise ValueError("Expected a nonempty function name prefix")
        args.extend(("--", "--only", prefix))
    return IncrementalResult(target, prefix, project.invoke("bazel", *args))


@dataclass(frozen=True)
class TrialComparison:
    """Two observations for one selection. Differences are not proof verdicts."""

    repeated: IncrementalResult
    fresh: IncrementalResult
    input_sha256: tuple[tuple[Path, str], ...]
    diagnostics: tuple[str, ...]

    @property
    def differences(self) -> tuple[str, ...]:
        """Compare unmodified command results, including Bazel's own messages."""
        left, right = self.repeated.command, self.fresh.command
        return tuple(
            field
            for field, differs in (
                ("returncode", left.returncode != right.returncode),
                ("stdout", left.stdout != right.stdout),
                ("stderr", left.stderr != right.stderr),
                (
                    "matching_functions",
                    self.repeated.matching_functions != self.fresh.matching_functions,
                ),
            )
            if differs
        )


def _digest(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"Expected a regular trial input: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@final
class IncrementalTrials:
    """Compare sequential .dev runs against empty Rattle state in a private session."""

    def __init__(
        self, project: Project, target: str, *, inputs: Iterable[str | Path]
    ) -> None:
        self._target = validate_target(target)
        if project.bazel is None:
            raise ValueError("No explicit path configured for bazel")
        self._project = Project(
            project.root, bazel=project.bazel, timeout=project.timeout
        )
        if isinstance(inputs, (str, Path)):
            raise TypeError("Pass an iterable of trial input paths")
        paths = tuple(project.root / path for path in inputs)
        if not paths:
            raise ValueError("Declare the files used by the trial")
        self._paths = tuple(dict.fromkeys((*paths, project.bazel)))
        self._session: tempfile.TemporaryDirectory[str] | None = None

    def __enter__(self) -> IncrementalTrials:
        if self._session is not None:
            raise RuntimeError("Trial session already open")
        self._session = tempfile.TemporaryDirectory(prefix="pyrattl-dev-")
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._session is not None:
            self._session.cleanup()
            self._session = None

    def compare(self, *, prefix: str) -> TrialComparison:
        """Run both trials now, checking the declared files around each invocation."""
        if self._session is None:
            raise RuntimeError("Use IncrementalTrials in a with statement")
        if not _PREFIX.fullmatch(prefix):
            raise ValueError("Expected a nonempty function name prefix")
        root = Path(self._session.name).absolute()
        repeated = root / "repeated"
        repeated.mkdir(exist_ok=True)
        inputs = tuple((path, _digest(path)) for path in self._paths)
        diagnostics: list[str] = []

        def run(label: str, state: Path) -> IncrementalResult:
            result = _run_trial(self._project, self._target, prefix, state)
            if result.command.returncode:
                diagnostics.append(f"{label}: exit {result.command.returncode}")
            no_tests = result.command.stdout.rstrip().endswith(
                b" has no tests to prove."
            )
            if no_tests:
                diagnostics.append(f"{label}: .dev reported no tests to prove")
            logic = state / "logic"
            if (
                not (state / "lock").is_file()
                or not logic.is_file()
                or not logic.stat().st_size
            ):
                diagnostics.append(f"{label}: missing .dev state markers")
            cache = state / "theorem.cache"
            if (
                not result.command.returncode
                and not no_tests
                and not (cache.is_dir() and any(cache.iterdir()))
            ):
                diagnostics.append(f"{label}: missing or empty .dev theorem cache")
            for path, digest in inputs:
                if _digest(path) != digest:
                    diagnostics.append(
                        f"{label}: input changed during comparison: {path}"
                    )
            return result

        trial = run("repeated", repeated)
        with tempfile.TemporaryDirectory(dir=root) as empty:
            fresh = run("fresh", Path(empty))
            left, right = repeated / "logic", Path(empty) / "logic"
            if left.is_file() and right.is_file() and _digest(left) != _digest(right):
                diagnostics.append("repeated and fresh .dev logic hashes differ")
        return TrialComparison(trial, fresh, inputs, tuple(diagnostics))

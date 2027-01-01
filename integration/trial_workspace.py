"""Reversible edits for trusted, offline incremental trial fixtures."""

from __future__ import annotations

import shutil
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl.incremental import IncrementalTrials, TrialComparison
from pyrattl.project import Project


@dataclass(frozen=True)
class Mutation:
    path: Path
    before_sha256: str
    after_sha256: str


def _regular_file(root: Path, relative: Path) -> Path:
    path = root / relative
    if (
        relative.anchor
        or ".." in relative.parts
        or path.resolve() != path
        or not path.is_file()
    ):
        raise ValueError(f"Expected a relative, regular fixture file: {relative}")
    return path


class TrialWorkspace:
    """One disposable session. Its relative-path edit history survives cleanup."""

    def __init__(
        self, root: Path, inputs: frozenset[Path], trials: IncrementalTrials
    ) -> None:
        self.root = root
        self._inputs = inputs
        self._trials = trials
        self.history: list[Mutation] = []

    def edit(self, relative: str | Path, data: bytes) -> Mutation:
        """Replace a declared file without writing through links or partial edits."""
        name = Path(relative)
        if name not in self._inputs:
            raise ValueError(f"Undeclared trial input: {name}")
        path = _regular_file(self.root, name)
        before = sha256(path.read_bytes()).hexdigest()
        with TemporaryDirectory(dir=path.parent) as directory:
            staged = Path(directory) / "input"
            staged.write_bytes(data)
            shutil.copymode(path, staged)
            change = Mutation(name, before, sha256(staged.read_bytes()).hexdigest())
            staged.replace(path)
            self.history.append(change)
        return change

    def compare(self, *, prefix: str) -> TrialComparison:
        """Keep both runs, including unknown coverage and raw diagnostic differences."""
        return self._trials.compare(prefix=prefix)


@contextmanager
def trial_workspace(
    source: Path, target: str, *, bazel: str | Path, inputs: Iterable[str | Path]
) -> Generator[TrialWorkspace, None, None]:
    """Copy only declared fixture files and the launcher, all relative to source.

    Edits accumulate across comparisons. Exiting, including via KeyboardInterrupt,
    discards the whole copy and both trial states. The launcher must be trusted.
    """
    source = source.resolve(strict=True)
    if isinstance(inputs, (str, Path)):
        raise TypeError("Pass an iterable of trial input paths")
    files = tuple(dict.fromkeys(Path(item) for item in inputs))
    if not files:
        raise ValueError("Declare the files used by the trial")
    launcher = Path(bazel)
    with TemporaryDirectory(prefix="pyrattl-trial-") as directory:
        root = Path(directory).resolve()
        if root.is_relative_to(source):
            raise ValueError("Trial temporary directory must be outside the source")
        for name in dict.fromkeys((*files, launcher)):
            original = _regular_file(source, name)
            destination = root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(original, destination)
        project = Project(root, bazel=launcher)
        with IncrementalTrials(project, target, inputs=files) as trials:
            yield TrialWorkspace(root, frozenset(files), trials)

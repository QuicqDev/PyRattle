"""Private staging for a trusted compiler producing one executable."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TypeVar

_Stream = TypeVar("_Stream", str, bytes)


def _build_executable(
    destination: Path,
    *,
    inputs: Iterable[Path],
    invoke: Callable[[Path], subprocess.CompletedProcess[_Stream]],
) -> subprocess.CompletedProcess[_Stream]:
    """Run invoke with a private --output and publish once, without replacement.

    The caller supplies existing inputs and a stable, trusted output directory.
    invoke must wait for all writers, including when interrupted.
    """
    parent = destination.parent.resolve(strict=True)
    target = parent / destination.name
    # Require live inputs. Any alias of one already occupies a directory entry,
    # including hard links. lstat also catches dangling destination symlinks.
    for source in inputs:
        source.stat()
    try:
        target.lstat()
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError(f"Output already exists: {target}")

    # Keep all driver-derived names on the destination filesystem, away from
    # the user's sidecars. Never scan or clean the destination directory.
    stage = Path(tempfile.mkdtemp(prefix=".pyrattl-", dir=parent))
    owned = stage.lstat()
    try:
        output = stage / "program"
        result = invoke(output)
        result.check_returncode()
        if not os.path.samestat(owned, stage.lstat()):
            raise OSError("Compiler staging directory changed")
        info = output.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or not info.st_size
            or not info.st_mode & stat.S_IXUSR
        ):
            raise ValueError(f"Invalid staged executable: {output}")
        # Atomic create-if-absent even if another writer won during invoke.
        # Never fall back to replacing the target or copying into a visible file.
        os.link(output, target, follow_symlinks=False)
        return result
    finally:
        if os.path.samestat(owned, stage.lstat()):
            shutil.rmtree(stage)

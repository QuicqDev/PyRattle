"""Resolve a declared executable in a filesystem-backed standalone package."""

import hashlib
import os
import stat
from collections.abc import Generator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from importlib.resources import files
from pathlib import Path
from types import ModuleType
from typing import BinaryIO

from standalone.build.manifest import PayloadFile, PayloadV1
from standalone.runtime import host

HostSnapshot = tuple[
    str, str, Mapping[str, object] | None, Sequence[AbstractSet[str]] | None, int | None
]


class IntegrityError(Exception):
    """The host or installed payload failed validation."""


def _directory(stack: ExitStack, name: str, parent: int | None) -> int:
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    stack.callback(os.close, fd)
    return fd


def _package_directory(stack: ExitStack, package: str | ModuleType) -> tuple[Path, int]:
    root = files(package)
    if not isinstance(root, Path) or not root.is_absolute() or ".." in root.parts:
        raise IntegrityError("expected an absolute filesystem package")
    directory = _directory(stack, root.anchor, None)
    for part in root.parts[1:]:
        directory = _directory(stack, part, directory)
    return root, directory


@contextmanager
def _regular_file(directory: int, name: str) -> Generator[BinaryIO, None, None]:
    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode):
        raise IntegrityError(f"not a regular file: {name}")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise IntegrityError(f"not a regular file: {name}")
        yield stream


def load_manifest(package: str | ModuleType) -> PayloadV1:
    """Read the installed manifest without traversing links or opening a FIFO."""
    try:
        with ExitStack() as stack:
            _, directory = _package_directory(stack, package)
            with _regular_file(directory, "payload.json") as stream:
                manifest = PayloadV1.from_json(stream.read())
                # pip extracts ordinary members with 0666 & ~umask and
                # executable members with that same mode plus all execute bits.
                # Anchor the profile to the installed manifest, never the target
                # itself or the current process umask. Only accept known profiles.
                mode = stat.S_IMODE(os.fstat(stream.fileno()).st_mode)
                if mode not in (0o600, 0o640, 0o644, 0o660, 0o664):
                    raise IntegrityError("unsupported installed manifest mode")
                installed = []
                for item in manifest.files:
                    if item.mode not in (0o644, 0o755):
                        raise IntegrityError("unsupported wheel member mode")
                    installed.append(replace(item, mode=mode | (item.mode & 0o111)))
                return replace(manifest, files=tuple(installed))
    except (
        ImportError,
        OSError,
        TypeError,
        AttributeError,
        ValueError,
        RecursionError,
    ) as exc:
        raise IntegrityError("invalid payload manifest") from exc


def _check(root: int, item: PayloadFile, executable: bool) -> None:
    *parents, name = item.path.split("/")
    with ExitStack() as stack:
        directory = root
        for part in parents:
            directory = _directory(stack, part, directory)
        with _regular_file(directory, name) as stream:
            mode = os.fstat(stream.fileno()).st_mode
            if stat.S_IMODE(mode) != item.mode:
                raise IntegrityError(f"unexpected file mode: {item.path}")
            if executable and not os.access(name, os.X_OK, dir_fd=directory):
                raise IntegrityError(f"not executable: {item.path}")
            digest = hashlib.sha256()
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
            if digest.hexdigest() != item.sha256:
                raise IntegrityError(f"SHA-256 mismatch: {item.path}")


def resolve(
    package: str | ModuleType,
    manifest: PayloadV1,
    entry: str,
    *,
    host_snapshot: HostSnapshot = ("", "", None, None, None),
) -> Path:
    """Check a trusted package and return its absolute entry path without launching.

    Supply the injected probe inputs explicitly. Unknown capabilities fail closed.
    The installation must remain unchanged between validation and launch.
    """
    supported, reasons = host.probe(*host_snapshot)
    if not supported:
        raise IntegrityError("unsupported host: " + ", ".join(reasons))
    if not any(item.path == entry for item in manifest.files):
        raise IntegrityError(f"undeclared executable: {entry}")
    try:
        with ExitStack() as stack:
            root, directory = _package_directory(stack, package)
            for item in manifest.files:
                try:
                    _check(directory, item, item.path == entry)
                except OSError as exc:
                    raise IntegrityError(f"cannot verify {item.path}: {exc}") from exc
        return root / entry
    except (ImportError, OSError, TypeError, AttributeError, ValueError) as exc:
        raise IntegrityError(f"cannot locate package resources: {exc}") from exc

"""Compile one unproved Rattle binary against prepared standard libraries."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import struct
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypeVar

from . import Program
from ._artifacts import _build_executable
from .compiler_diagnostics import Diagnostic, parse_diagnostics
from .project import CommandResult, Project

__all__ = ["CompileError", "CompileResult", "compile_binary"]

_Path = str | os.PathLike[str]
_DigestPath = TypeVar("_DigestPath", bound=_Path)


@dataclass(frozen=True)
class CompileResult:
    """A published executable and the command that produced it."""

    output: Path
    program: Program
    command: CommandResult
    proofs_skipped: Literal[True] = True

    @property
    def diagnostics(self) -> tuple[Diagnostic, ...]:
        """Parse compiler stderr without discarding unrecognized output."""
        return parse_diagnostics(self.command.stderr)


class CompileError(RuntimeError):
    """Compilation or publication failed after the compiler returned."""

    def __init__(self, message: str, command: CommandResult) -> None:
        super().__init__(message)
        self.command = command
        self.diagnostics = parse_diagnostics(command.stderr)


def _check_name(name: str) -> None:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name) or name in {
        "_",
        "crate",
        "self",
        "Self",
        "super",
        "extern",
    }:
        raise ValueError(f"Invalid Rattle crate name: {name!r}")


def _check_file(path: Path) -> None:
    info = path.stat()
    if (
        not stat.S_ISREG(info.st_mode)
        or not info.st_size
        or not os.access(path, os.R_OK)
    ):
        raise ValueError(f"Expected a readable, nonempty file: {path}")


def _input(root: Path, value: _Path, suffix: str) -> Path:
    path = root / value
    if path.suffix != suffix or any(c in str(path) for c in ",=\0\r\n"):
        raise ValueError(f"Expected an unambiguous {suffix} path: {path}")
    str(path).encode("utf-8")
    _check_file(path)
    return path


def _check_executable(path: Path) -> None:
    """Check the pinned linker's ELF64 layout without loading or running it."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Expected a regular staged executable")
    size = info.st_size
    with path.open("rb") as image:
        header = image.read(64)
        if len(header) != 64 or not header.startswith(b"\x7fELF\x02\x01\x01"):
            raise ValueError("Expected a little-endian ELF64 executable")
        kind, machine, version, entry, phoff, shoff = struct.unpack_from(
            "<HHIQQQ", header, 16
        )
        ehsize, phsize, phnum, shsize, shnum = struct.unpack_from("<5H", header, 52)
        # ET_DYN, EM_X86_64. Linux limits the program header table to 64 KiB.
        if (
            (kind, machine, version) != (3, 62, 1)
            or (ehsize, phsize, shsize) != (64, 56, 64)
            or phoff != ehsize
            or not 0 < phnum * phsize <= 65536
            or not shnum
            or shoff < phoff + phnum * phsize
            or shoff + shnum * shsize > size
        ):
            raise ValueError("Invalid or truncated x86-64 ELF header tables")

        executable_entry = False
        for _ in range(phnum):
            segment = image.read(phsize)
            if len(segment) != phsize:
                raise ValueError("Truncated ELF program header")
            tag, flags, offset, address, _, filesz, memsz, _ = struct.unpack(
                "<II6Q", segment
            )
            if offset + filesz > size:
                raise ValueError("ELF segment extends beyond the executable")
            if tag == 1:  # PT_LOAD
                if filesz > memsz:
                    raise ValueError("ELF load segment exceeds its memory size")
                if flags & 1 and address <= entry < address + filesz:
                    executable_entry = True
        if not executable_entry:
            raise ValueError("ELF entry point is outside executable file data")


def _check_digests(
    project: Project, inputs: list[Path], expected: Mapping[_DigestPath, str]
) -> None:
    allowed = set(inputs)
    if project.rattle is not None:
        allowed.add(project.rattle)
    for value, digest in expected.items():
        path = project.root / value
        if path not in allowed:
            raise ValueError(f"Unexpected compiler input: {path}")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"Expected a lowercase SHA-256 digest for {path}")
        _check_file(path)
        checksum = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(chunk)
        if checksum.hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch: {path}")


def compile_binary(
    project: Project,
    source: _Path,
    *,
    output: _Path,
    crate_name: str,
    libraries: Mapping[str, _Path],
    dependencies: Sequence[str],
    allow_unproved: bool = False,
    expected_sha256: Mapping[_DigestPath, str] | None = None,
) -> CompileResult:
    """Build one .rt root with explicit direct dependencies and prepared .rti files.

    Relative paths use the project root. Only allow_unproved=True permits a
    build. expected_sha256 checks the listed tool, source or library paths
    before launch. CompileError.command retains both byte streams after a completed run.
    """
    if allow_unproved is not True:
        raise ValueError("Standalone builds skip all proofs. Set allow_unproved=True")
    _check_name(crate_name)
    if not isinstance(libraries, Mapping):
        raise TypeError("Expected a mapping of library names to interfaces")
    prepared = dict(libraries)
    if not prepared or crate_name in prepared:
        raise ValueError("Supply prepared libraries distinct from the binary crate")
    if isinstance(dependencies, str):
        raise TypeError("Pass a sequence of dependency names, not one string")
    direct = tuple(dependencies)
    if (
        not direct
        or len(set(direct)) != len(direct)
        or not set(direct) <= prepared.keys()
    ):
        raise ValueError(
            "Expected unique direct dependencies from the prepared libraries"
        )

    main = _input(project.root, source, ".rt")
    inputs = [main]
    crates: list[str] = []
    for name, value in prepared.items():
        _check_name(name)
        interface = _input(project.root, value, ".rti")
        inputs.append(interface)
        # Default (Dev) codegen reads objects and exports beside the interface.
        for suffix in (".rtc", ".rts", ".rtg"):
            companion = interface.with_suffix(suffix)
            _check_file(companion)
            inputs.append(companion)
        crates.append(f"{name}={interface}")
    crates.append(f"{crate_name}={main},{','.join(direct)}")

    if expected_sha256 is not None:
        _check_digests(project, inputs, expected_sha256)

    target = project.root / output
    # Resolve the parent only. A dangling destination symlink is occupied.
    target = target.parent.resolve(strict=True) / target.name
    command: CommandResult | None = None

    def invoke(staged: Path) -> subprocess.CompletedProcess[bytes]:
        nonlocal command
        command = project.invoke(
            "rattle",
            "build",
            "--unproved",
            "--crate-name",
            crate_name,
            "--output",
            str(staged),
            "--library-crates",
            ",".join(prepared),
            *crates,
        )
        if command.returncode == 0:
            _check_executable(staged)
        return subprocess.CompletedProcess(
            command.argv, command.returncode, command.stdout, command.stderr
        )

    try:
        _build_executable(target, inputs=inputs, invoke=invoke)
    except (subprocess.CalledProcessError, OSError, ValueError) as exc:
        if command is None:
            raise
        raise CompileError(str(exc), command) from exc
    assert command is not None
    return CompileResult(target, Program(target), command)

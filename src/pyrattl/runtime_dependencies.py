"""Bounded, read-only inspection of ELF runtime metadata.

This module parses ELF bytes directly. It never invokes a loader, ``ldd`` or the
inspected file, so it is suitable for auditing an untrusted build artifact.
"""

from __future__ import annotations

import os
import stat
import struct
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "ElfInspectionError",
    "RuntimeDependencyReport",
    "inspect_elf_dependencies",
    "inspect_runtime_dependencies",
]

_Path = str | os.PathLike[str]
_MAX_FILE_SIZE = 64 * 1024 * 1024
_MAX_PROGRAM_HEADERS = 1024
_MAX_DYNAMIC_ENTRIES = 4096
_MAX_DEPENDENCIES = 256
_MAX_STRING_TABLE = 1024 * 1024


class ElfInspectionError(ValueError):
    """The file is not a supported, safely bounded ELF image."""


@dataclass(frozen=True)
class RuntimeDependencyReport:
    """Runtime metadata obtained from one ELF image without executing it."""

    path: Path
    machine: str
    interpreter: str | None
    needed: tuple[str, ...]
    versions: tuple[str, ...]
    runpaths: tuple[str, ...]
    isa_notes: tuple[str, ...]
    bytes: int
    unknowns: tuple[str, ...]

    @property
    def soname(self) -> str | None:
        return self._soname

    @property
    def runpath(self) -> str | None:
        return self.runpaths[0] if self.runpaths else None

    @property
    def rpath(self) -> str | None:
        return self.runpaths[0] if self.runpaths else None

    _soname: str | None = None

    @property
    def dependencies(self) -> tuple[str, ...]:
        """The ELF ``DT_NEEDED`` entries in file order."""
        return self.needed


def _read_at(stream: object, offset: int, size: int, limit: int) -> bytes:
    if offset < 0 or size < 0 or offset > limit or size > limit - offset:
        raise ElfInspectionError("ELF table exceeds the bounded file")
    # BufferedReader supports seek/read, and keeping this helper local makes
    # every read subject to the same limit.
    stream.seek(offset)  # type: ignore[attr-defined]
    data = stream.read(size)  # type: ignore[attr-defined]
    if len(data) != size:
        raise ElfInspectionError("Truncated ELF table")
    return data


def _cstring(table: bytes, offset: int) -> str:
    if offset < 0 or offset >= len(table):
        raise ElfInspectionError("ELF string offset is outside the string table")
    end = table.find(b"\0", offset)
    if end < 0:
        raise ElfInspectionError("Unterminated ELF string")
    try:
        return table[offset:end].decode("utf-8", "strict")
    except UnicodeDecodeError as exc:
        raise ElfInspectionError("ELF string table is not UTF-8") from exc


def inspect_runtime_dependencies(path: _Path) -> RuntimeDependencyReport:
    """Inspect ``PT_INTERP`` and ``DT_NEEDED`` metadata from an ELF64 file.

    The parser accepts little-endian x86-64 ELF images and uses fixed bounds for
    file size, program headers, dynamic entries and string tables. No process is
    started and no system dependency resolver is consulted.
    """
    image = Path(path).absolute()
    try:
        info = image.stat()
    except OSError as exc:
        raise ElfInspectionError(f"Cannot stat ELF image: {image}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise ElfInspectionError("Expected a regular ELF image")
    if info.st_size > _MAX_FILE_SIZE:
        raise ElfInspectionError("ELF image exceeds the bounded file size")
    size = info.st_size
    with image.open("rb") as stream:
        header = _read_at(stream, 0, 64, size)
        if header[:7] != b"\x7fELF\x02\x01\x01":
            raise ElfInspectionError("Expected a little-endian ELF64 image")
        kind, machine, version, _entry, phoff, _shoff = struct.unpack_from(
            "<HHIQQQ", header, 16
        )
        ehsize, phsize, phnum = struct.unpack_from("<3H", header, 52)
        if kind not in (2, 3) or version != 1:
            raise ElfInspectionError("Expected an ELF executable or shared object")
        if machine != 62:
            raise ElfInspectionError(f"Unsupported ELF machine: {machine}")
        if ehsize != 64 or phsize != 56 or not 0 < phnum <= _MAX_PROGRAM_HEADERS:
            raise ElfInspectionError("Invalid ELF program header table")
        ph_table_size = phnum * phsize
        _read_at(stream, phoff, ph_table_size, size)

        loads: list[tuple[int, int, int, int]] = []
        dynamic: tuple[int, int] | None = None
        interpreter: str | None = None
        for index in range(phnum):
            raw = _read_at(stream, phoff + index * phsize, phsize, size)
            tag, _flags, offset, address, _paddr, filesz, _memsz, _align = (
                struct.unpack("<II6Q", raw)
            )
            if offset > size or filesz > size - offset:
                raise ElfInspectionError("ELF segment exceeds the image")
            if tag == 1:
                loads.append((address, offset, filesz, _memsz))
            elif tag == 3:
                if filesz == 0 or filesz > 4096:
                    raise ElfInspectionError("Invalid ELF interpreter segment")
                value = _read_at(stream, offset, filesz, size)
                if not value.endswith(b"\0"):
                    raise ElfInspectionError("Unterminated ELF interpreter")
                try:
                    interpreter = value[:-1].decode("utf-8", "strict")
                except UnicodeDecodeError as exc:
                    raise ElfInspectionError("ELF interpreter is not UTF-8") from exc
            elif tag == 2:
                if filesz > _MAX_DYNAMIC_ENTRIES * 16:
                    raise ElfInspectionError("ELF dynamic table exceeds the bound")
                dynamic = (offset, filesz)

        if dynamic is None:
            return RuntimeDependencyReport(
                image,
                "x86_64",
                interpreter,
                (),
                (),
                (),
                (),
                size,
                ("No PT_DYNAMIC segment",),
            )
        dyn_offset, dyn_size = dynamic
        entries: list[tuple[int, int]] = []
        terminated = False
        for offset in range(dyn_offset, dyn_offset + dyn_size, 16):
            raw = _read_at(stream, offset, 16, size)
            tag, value = struct.unpack("<qQ", raw)
            if tag == 0:
                terminated = True
                break
            entries.append((tag, value))
            if len(entries) >= _MAX_DYNAMIC_ENTRIES:
                raise ElfInspectionError("ELF dynamic table has too many entries")
        if not terminated:
            raise ElfInspectionError("Unterminated ELF dynamic table")

        def virtual_to_file(address: int, length: int = 1) -> int:
            for start, file_offset, filesz, memsz in loads:
                if (
                    start <= address
                    and address - start <= filesz
                    and length <= filesz - (address - start)
                ):
                    return file_offset + address - start
            raise ElfInspectionError(
                "ELF dynamic pointer is outside file-backed segments"
            )

        needed_values = [value for tag, value in entries if tag == 1]
        strings = next((value for tag, value in entries if tag == 5), None)
        if strings is None:
            if needed_values:
                raise ElfInspectionError("DT_NEEDED entries require DT_STRTAB")
            return RuntimeDependencyReport(
                image,
                "x86_64",
                interpreter,
                (),
                (),
                (),
                (),
                size,
                ("No DT_STRTAB metadata",),
            )
        strsz = next((value for tag, value in entries if tag == 10), None)
        if strsz is None or strsz > _MAX_STRING_TABLE:
            raise ElfInspectionError("Invalid or oversized ELF string table")
        string_offset = virtual_to_file(strings, strsz)
        table = _read_at(stream, string_offset, strsz, size)

        values: dict[int, list[str]] = {1: [], 14: [], 15: [], 29: []}
        for tag, value in entries:
            if tag in values:
                values[tag].append(_cstring(table, value))
        if len(values[1]) > _MAX_DEPENDENCIES:
            raise ElfInspectionError("ELF has too many runtime dependencies")
        runpaths: list[str] = []
        for value in (*values[15], *values[29]):
            runpaths.extend(part for part in value.split(":") if part)
        version_names: list[str] = []
        verneed = next((value for tag, value in entries if tag == 0x6FFFFFFE), None)
        verneed_count = next((value for tag, value in entries if tag == 0x6FFFFFFF), 0)
        if verneed is not None:
            if verneed_count > _MAX_DEPENDENCIES:
                raise ElfInspectionError("ELF has too many version records")
            current = verneed
            for _ in range(verneed_count):
                record = _read_at(stream, virtual_to_file(current, 16), 16, size)
                _version, aux_count, _file, aux_offset, next_record = struct.unpack(
                    "<HHIII", record
                )
                aux = current + aux_offset
                for _ in range(aux_count):
                    raw_aux = _read_at(stream, virtual_to_file(aux, 16), 16, size)
                    _hash, _flags, _other, name_offset, next_aux = struct.unpack(
                        "<IHHII", raw_aux
                    )
                    version_names.append(_cstring(table, name_offset))
                    if not next_aux:
                        break
                    aux += next_aux
                if not next_record:
                    break
                current += next_record
        versions = tuple(version_names)
        unknowns = (
            () if versions else ("ELF symbol-version requirements were not present",)
        )
        return RuntimeDependencyReport(
            image,
            "x86_64",
            interpreter,
            tuple(values[1]),
            versions,
            tuple(runpaths),
            (),
            size,
            unknowns,
            values[14][0] if values[14] else None,
        )


inspect_elf_dependencies = inspect_runtime_dependencies

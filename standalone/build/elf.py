"""Read Linux x86-64 ELF runtime declarations without invoking a loader."""

from __future__ import annotations

import hashlib
import os
import stat
import struct
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from io import BytesIO
from typing import BinaryIO

_MAX_IMAGE = 64 << 20
_MAX_NAMES = 256
_MAX_TEXT = 4096
_VERNEED = 0x6FFFFFFE
_VERNEEDNUM = 0x6FFFFFFF


class ElfInspectionError(ValueError):
    """Unsupported, malformed or oversized image."""


@dataclass(frozen=True)
class Report:
    machine: str
    interpreter: str | None
    needed: tuple[str, ...]
    versions: tuple[str, ...]
    runpaths: tuple[str, ...]
    isa_notes: tuple[str, ...]
    bytes: int
    unknowns: tuple[str, ...]
    sha256: str


def _read(stream: BinaryIO, offset: int, length: int, size: int) -> bytes:
    if offset + length > size:
        raise ElfInspectionError("ELF range outside image")
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise ElfInspectionError("Truncated ELF data")
    return data


def _string(table: bytes, offset: int, *, allow_empty: bool = False) -> str:
    end = table.find(b"\0", offset, offset + _MAX_TEXT)
    if end < 0 or (end == offset and not allow_empty):
        raise ElfInspectionError("Invalid ELF string offset, length or terminator")
    try:
        return table[offset:end].decode()
    except UnicodeDecodeError as exc:
        raise ElfInspectionError("Invalid UTF-8 in ELF metadata") from exc


def _isa(data: bytes) -> set[str]:
    """Decode GNU_PROPERTY_X86_ISA_1_NEEDED in ELF64 property notes."""
    result: set[str] = set()
    pos = 0
    while pos < len(data):
        if len(data) - pos < 12:
            raise ElfInspectionError("Truncated note header")
        namesz, descsz, kind = struct.unpack_from("<III", data, pos)
        pos += 12
        start = pos + ((namesz + 3) & ~3)
        end = start + descsz
        following = (end + 3) & ~3
        if following > len(data):
            raise ElfInspectionError("Truncated note")
        if kind == 5 and data[pos : pos + namesz] == b"GNU\0":
            while start < end:
                if end - start < 8:
                    raise ElfInspectionError("Truncated GNU property")
                tag, length = struct.unpack_from("<II", data, start)
                start += 8
                after = start + ((length + 7) & ~7)
                if after > end:
                    raise ElfInspectionError("Invalid GNU property size")
                if tag == 0xC0008002:
                    if length != 4:
                        raise ElfInspectionError("Invalid ISA property")
                    mask = struct.unpack_from("<I", data, start)[0]
                    if mask & ~15:
                        raise ElfInspectionError("Unsupported ISA requirement")
                    for bit, level in enumerate(("baseline", "v2", "v3", "v4")):
                        if mask & (1 << bit):
                            result.add("x86-64-" + level)
                start = after
        pos = following
    return result


@dataclass(frozen=True)
class _Load:
    address: int
    offset: int
    length: int


def _mapped(loads: list[_Load], address: int, length: int) -> int:
    offsets = [
        load.offset + address - load.address
        for load in loads
        if load.address <= address and address + length <= load.address + load.length
    ]
    if len(offsets) != 1:
        raise ElfInspectionError("Missing or ambiguous file-backed ELF mapping")
    return offsets[0]


def _versions(
    stream: BinaryIO,
    size: int,
    loads: list[_Load],
    table: bytes,
    address: int,
    count: int,
) -> tuple[str, ...]:
    if not 1 <= count <= _MAX_NAMES:
        raise ElfInspectionError("Invalid version record count")
    # Verneed and Vernaux are independent chains. lld can place all the
    # headers first. Check disjoint file ranges without assuming their order.
    occupied: set[int] = set()

    def read_record(pointer: int) -> bytes:
        offset = _mapped(loads, pointer, 16)
        span = range(offset, offset + 16)
        if not occupied.isdisjoint(span):
            raise ElfInspectionError("Overlapping version records")
        occupied.update(span)
        return _read(stream, offset, 16, size)

    names: list[str] = []
    for index in range(count):
        record = read_record(address)
        version, n, library, aux, step = struct.unpack("<HHIII", record)
        if version != 1 or not n or n + len(names) > _MAX_NAMES or aux < 16:
            raise ElfInspectionError("Invalid version requirements")
        _string(table, library)
        for i in range(n):
            data = read_record(address + aux)
            name, delta = struct.unpack_from("<II", data, 8)
            names.append(_string(table, name))
            if delta < 16 if i + 1 < n else delta != 0:
                raise ElfInspectionError("Invalid version auxiliary chain")
            aux += delta
        if step < 16 if index + 1 < count else step != 0:
            raise ElfInspectionError("Invalid version record chain")
        address += step
    return tuple(names)


def _dynamic(
    stream: BinaryIO, size: int, loads: list[_Load], data: bytes
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    tags: dict[int, int] = {}
    needed: list[tuple[int, int]] = []
    audit = {0x6FFFFEFB, 0x6FFFFEFC}  # DT_DEPAUDIT, DT_AUDIT
    for tag, value in struct.iter_unpack("<qQ", data):
        if tag == 0:
            break
        # DT_NEEDED, DT_AUXILIARY and DT_FILTER also name loader inputs.
        if tag in (1, 0x7FFFFFFD, 0x7FFFFFFF) or tag in audit:
            if len(needed) >= _MAX_NAMES:
                raise ElfInspectionError("Too many dependencies")
            needed.append((tag, value))
        elif tag in (5, 10, 14, 15, 29, _VERNEED, _VERNEEDNUM):
            if tag in tags:
                raise ElfInspectionError("Duplicate dynamic tag")
            tags[tag] = value
    else:
        raise ElfInspectionError("Unterminated dynamic table")
    if not tags and not needed:
        return (), (), ()
    if 5 not in tags:
        raise ElfInspectionError("Missing DT_STRTAB")
    length = tags.get(10, 0)
    if not 0 < length <= 1 << 20:
        raise ElfInspectionError("Invalid DT_STRSZ")
    table = _read(stream, _mapped(loads, tags[5], length), length, size)
    if table[0] or table[-1]:
        raise ElfInspectionError("Unterminated string table")
    if 14 in tags:
        _string(table, tags[14])
    paths = tuple(
        part
        for tag in (15, 29)
        if tag in tags
        for part in _string(table, tags[tag], allow_empty=True).split(":")
    )
    if len(paths) > _MAX_NAMES:
        raise ElfInspectionError("Too many search paths")
    if (_VERNEED in tags) != (_VERNEEDNUM in tags):
        raise ElfInspectionError("Incomplete version requirements")
    versions = (
        _versions(stream, size, loads, table, tags[_VERNEED], tags[_VERNEEDNUM])
        if _VERNEED in tags
        else ()
    )
    libraries = []
    for tag, offset in needed:
        name = _string(table, offset)
        libraries.extend(name.split(":") if tag in audit else [name])
        if len(libraries) > _MAX_NAMES:
            raise ElfInspectionError("Too many dependencies")
    return tuple(libraries), versions, paths


def inspect(
    image: bytes | str | os.PathLike[str], *, available: AbstractSet[str] = frozenset()
) -> Report:
    """Inspect bytes or a regular file. Only explicit inventory names satisfy DT_NEEDED.

    Unknowns flag portability risks. ISA declarations never certify host support.
    No library, interpreter or search path from the image is opened.
    """
    if isinstance(image, bytes):
        return _inspect(image, available)
    if not stat.S_ISREG(os.stat(image).st_mode):
        raise ElfInspectionError("Expected a regular file")
    with open(
        image,
        "rb",
        opener=lambda path, flags: os.open(path, flags | getattr(os, "O_NONBLOCK", 0)),
    ) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ElfInspectionError("Expected a regular file")
        if info.st_size > _MAX_IMAGE:
            raise ElfInspectionError("Image exceeds 64 MiB")
        return _inspect(stream.read(_MAX_IMAGE + 1), available)


def _inspect(image: bytes, available: AbstractSet[str]) -> Report:
    size = len(image)
    stream = BytesIO(image)
    if size > _MAX_IMAGE:
        raise ElfInspectionError("Image exceeds 64 MiB")
    header = _read(stream, 0, 64, size)
    if not header.startswith(b"\x7fELF\x02\x01\x01") or header[7] not in (0, 3):
        raise ElfInspectionError("Expected little-endian Linux ELF64")
    kind, machine, version, _, phoff = struct.unpack_from("<HHIQQ", header, 16)
    ehsize, phsize, count = struct.unpack_from("<HHH", header, 52)
    if machine != 62:
        raise ElfInspectionError("Unsupported machine")
    if (
        kind not in (2, 3)
        or version != 1
        or ehsize != 64
        or phoff < 64
        or phsize != 56
        or not 1 <= count <= 1024
    ):
        raise ElfInspectionError("Invalid ELF header")
    headers = _read(stream, phoff, count * 56, size)
    loads: list[_Load] = []
    dynamic: _Load | None = None
    interpreter = None
    notes: set[str] = set()
    budget = 65536
    for tag, _, offset, address, _, length, memsz, _ in struct.iter_unpack(
        "<II6Q", headers
    ):
        if tag == 0:
            continue
        if offset + length > size or address + memsz > 1 << 64:
            raise ElfInspectionError("Invalid segment range")
        if tag == 1:
            if length > memsz:
                raise ElfInspectionError("Invalid load size")
            loads.append(_Load(address, offset, length))
        elif tag == 2:
            if dynamic or length % 16 or not 0 < length <= min(memsz, 65536):
                raise ElfInspectionError("Invalid dynamic segment")
            dynamic = _Load(address, offset, length)
        elif tag == 3:
            if interpreter is not None or not 2 <= length <= _MAX_TEXT:
                raise ElfInspectionError("Invalid interpreter size or duplicate")
            raw = _read(stream, offset, length, size)
            if raw[-1] or b"\0" in raw[:-1]:
                raise ElfInspectionError("Invalid interpreter terminator")
            interpreter = _string(raw, 0)
        elif tag in (4, 0x6474E553):  # PT_NOTE or PT_GNU_PROPERTY
            budget -= length
            if budget < 0:
                raise ElfInspectionError("Note budget exceeded")
            notes.update(_isa(_read(stream, offset, length, size)))
    if not any(load.length for load in loads):
        raise ElfInspectionError("Missing file-backed PT_LOAD")
    needed: tuple[str, ...] = ()
    versions: tuple[str, ...] = ()
    paths: tuple[str, ...] = ()
    if dynamic:
        if _mapped(loads, dynamic.address, dynamic.length) != dynamic.offset:
            raise ElfInspectionError("Inconsistent dynamic segment mapping")
        needed, versions, paths = _dynamic(
            stream, size, loads, _read(stream, dynamic.offset, dynamic.length, size)
        )
    unknowns = [
        f"Unresolved library: {name}" for name in needed if name not in available
    ]
    if interpreter is not None and not interpreter.startswith("/"):
        unknowns.append(f"Relative interpreter: {interpreter}")
    for path in paths:
        if path.startswith("/"):
            unknowns.append(f"Absolute search path: {path}")
        elif not path:
            unknowns.append("Empty search path uses working directory")
        elif path.split("/", 1)[0] not in ("$ORIGIN", "${ORIGIN}"):
            unknowns.append(f"Relative search path: {path}")
        else:
            # The executable lives one directory below the package root (bin/).
            depth = 1
            for part in path.split("/")[1:]:
                if part == "..":
                    depth -= 1
                elif part not in ("", "."):
                    depth += 1
                if depth < 0:
                    unknowns.append(f"Search path escapes package: {path}")
                    break
    if not notes:
        unknowns.append("ISA requirements unknown: no GNU ISA needed note")
    return Report(
        "x86_64",
        interpreter,
        needed,
        versions,
        paths,
        tuple(sorted(notes)),
        size,
        tuple(unknowns),
        hashlib.sha256(image).hexdigest(),
    )

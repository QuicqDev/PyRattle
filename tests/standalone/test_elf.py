"""Synthetic ELF records only. No compiler, loader or host libraries required."""

import hashlib
import struct
from pathlib import Path
from unittest.mock import patch

import pytest

from standalone.build.elf import ElfInspectionError, inspect

_BASE = 0x400000
_DYNAMIC = 0x200
_STRINGS = 0x300
_VERSION = 0x400
_NOTE = 0x500


def fixture(*, dynamic: bool = True, isa: int | None = None) -> bytes:
    image = bytearray(0x600)
    image[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHIQQ", image, 16, 3 if dynamic else 2, 62, 1, _BASE + 0x180, 64)
    segments: list[bytes] = []

    def segment(tag: int, offset: int, data: bytes) -> None:
        image[offset : offset + len(data)] = data
        segments.append(
            struct.pack(
                "<II6Q", tag, 5, offset, _BASE + offset, 0, len(data), len(data), 8
            )
        )

    segment(1, 0, bytes(image))
    if dynamic:
        segment(3, 0x180, b"/lib/ld-test.so\0")
        strings = b"\0libone.so\0libtwo.so\0$ORIGIN/lib:/opt/test::relative\0TEST_1.0\0TEST_2.0\0"
        image[_STRINGS : _STRINGS + len(strings)] = strings
        tags = [
            (5, _BASE + _STRINGS),
            (10, len(strings)),
            (1, 1),
            (1, strings.index(b"libtwo")),
            (29, strings.index(b"$")),
            (0x6FFFFFFE, _BASE + _VERSION),
            (0x6FFFFFFF, 1),
            (0, 0),
        ]
        segment(2, _DYNAMIC, b"".join(struct.pack("<qQ", *item) for item in tags))
        struct.pack_into("<HHIII", image, _VERSION, 1, 1, 1, 16, 0)
        struct.pack_into(
            "<IHHII", image, _VERSION + 16, 0, 0, 2, strings.index(b"TEST"), 0
        )
    if isa is not None:
        segment(
            4,
            _NOTE,
            struct.pack("<III4sIIII", 4, 16, 5, b"GNU\0", 0xC0008002, 4, isa, 0),
        )
    struct.pack_into("<HHH", image, 52, 64, 56, len(segments))
    image[64 : 64 + 56 * len(segments)] = b"".join(segments)
    return bytes(image)


def test_dynamic_inventory_without_execution(tmp_path: Path) -> None:
    data = fixture(isa=2)
    path = tmp_path / "stand-in"
    path.write_bytes(data)
    with (
        patch("subprocess.Popen", side_effect=AssertionError),
        patch("subprocess.run", side_effect=AssertionError),
        patch("os.system", side_effect=AssertionError),
        patch("os.execve", side_effect=AssertionError),
        patch("ctypes.CDLL", side_effect=AssertionError),
    ):
        report = inspect(path, available={"libone.so"})
        assert report == inspect(data, available={"libone.so"})
    assert report.machine == "x86_64"
    assert report.interpreter == "/lib/ld-test.so"
    assert report.needed == ("libone.so", "libtwo.so")
    assert report.runpaths == ("$ORIGIN/lib", "/opt/test", "", "relative")
    assert report.versions == ("TEST_1.0",)
    assert report.isa_notes == ("x86-64-v2",)
    assert report.bytes == len(data)
    assert report.sha256 == hashlib.sha256(data).hexdigest()
    assert report.unknowns == (
        "Unresolved library: libtwo.so",
        "Absolute search path: /opt/test",
        "Empty search path uses working directory",
        "Relative search path: relative",
    )


def test_static_without_notes_never_implies_isa() -> None:
    report = inspect(fixture(dynamic=False))
    assert report.interpreter is None
    assert report.needed == report.versions == report.runpaths == report.isa_notes == ()
    assert "ISA" in report.unknowns[0]


def test_versions_do_not_establish_isa_or_host_availability() -> None:
    report = inspect(fixture())
    assert report.versions and not report.isa_notes
    assert "ISA" in report.unknowns[-1]
    assert report.unknowns[:2] == (
        "Unresolved library: libone.so",
        "Unresolved library: libtwo.so",
    )


def two_libraries(*, grouped: bool) -> bytearray:
    # lld groups Verneed headers before their Vernaux records. GNU ld
    # can instead interleave each header with its own auxiliary records.
    image = bytearray(fixture())
    struct.pack_into("<Q", image, _DYNAMIC + 104, 2)
    second, first_aux = (16, 32) if grouped else (32, 16)
    struct.pack_into("<HHIII", image, _VERSION, 1, 1, 1, first_aux, second)
    struct.pack_into(
        "<HHIII",
        image,
        _VERSION + second,
        1,
        1,
        image.index(b"libtwo") - _STRINGS,
        48 - second,
        0,
    )
    for index, offset in enumerate((first_aux, 48)):
        name = image.index((b"TEST_1", b"TEST_2")[index]) - _STRINGS
        struct.pack_into("<IHHII", image, _VERSION + offset, 0, 0, 2 + index, name, 0)
    return image


@pytest.mark.parametrize("grouped", [True, False])
def test_version_record_layouts(grouped: bool) -> None:
    assert inspect(bytes(two_libraries(grouped=grouped))).versions == (
        "TEST_1.0",
        "TEST_2.0",
    )


@pytest.mark.parametrize("offset", [16, 20, 36, 48])
def test_overlapping_version_records(offset: int) -> None:
    image = two_libraries(grouped=True)
    struct.pack_into("<I", image, _VERSION + 8, offset)
    with pytest.raises(ElfInspectionError):
        inspect(bytes(image))


@pytest.mark.parametrize(
    "path, escapes",
    [
        (b"$ORIGIN/../lib", False),
        (b"$ORIGIN/../../lib", True),
        (b"${ORIGIN}/a/../../../lib", True),
    ],
)
def test_origin_stays_inside_package(path, escapes):
    original = b"$ORIGIN/lib:/opt/test::relative"
    data = fixture(isa=1).replace(original, path.ljust(len(original), b"\0"))
    report = inspect(data, available={"libone.so", "libtwo.so"})
    assert bool(report.unknowns) is escapes


def test_relative_interpreter():
    data = fixture(isa=1).replace(b"/lib/ld-test.so", b".lib/ld-test.so")
    assert "Relative interpreter: .lib/ld-test.so" in inspect(data).unknowns


def test_rpath() -> None:
    image = bytearray(fixture())
    struct.pack_into("<q", image, _DYNAMIC + 64, 15)
    assert "Absolute search path: /opt/test" in inspect(bytes(image)).unknowns


@pytest.mark.parametrize("length", [0, 6, 63, 80, 0x20F, 0x5FF])
def test_truncated(length: int) -> None:
    with pytest.raises(ElfInspectionError):
        inspect(fixture()[:length])


@pytest.mark.parametrize(
    ("offset", "fmt", "value", "error"),
    [
        (4, "B", 1, "ELF64"),
        (5, "B", 2, "ELF64"),
        (18, "H", 183, "machine"),
        (32, "Q", 2**64 - 1, "outside"),
        (56, "H", 1025, "header"),
        (64, "I", 0, "PT_LOAD"),
        (64 + 40, "Q", 10, "load size"),
        (120 + 8, "Q", 0x600, "segment range"),
        (0x181, "B", 0, "interpreter"),
        (176 + 32, "Q", 127, "dynamic segment"),
        (176 + 16, "Q", _BASE + 1, "mapping"),
        (_DYNAMIC, "q", 12, "DT_STRTAB"),
        (_DYNAMIC + 8, "Q", _BASE + 0x5FF, "mapping"),
        (_DYNAMIC + 24, "Q", 2**20 + 1, "DT_STRSZ"),
        (_DYNAMIC + 40, "Q", 0xFFFF, "string offset"),
        (_DYNAMIC + 96, "q", 12, "Incomplete version"),
        (_DYNAMIC + 104, "Q", 257, "record count"),
        (_DYNAMIC + 112, "q", 12, "Unterminated dynamic"),
        (_VERSION + 2, "H", 65535, "version requirements"),
        (_VERSION + 2, "H", 2, "auxiliary chain"),
        (_VERSION + 8, "I", 0xFFFF, "mapping"),
        (_VERSION + 12, "I", 16, "record chain"),
        (_NOTE + 4, "I", 0xFFFF, "Truncated note"),
        (_NOTE + 20, "I", 128, "property size"),
        (_NOTE + 24, "I", 16, "Unsupported ISA"),
    ],
)
def test_malformed(offset: int, fmt: str, value: int, error: str) -> None:
    image = bytearray(fixture(isa=1))
    struct.pack_into("<" + fmt, image, offset, value)
    with pytest.raises(ElfInspectionError, match=error):
        inspect(bytes(image))


@pytest.mark.parametrize("tag", (0x7FFFFFFD, 0x7FFFFFFF, 0x6FFFFEFB, 0x6FFFFEFC))
def test_additional_loader_inputs(tag):
    image = bytearray(fixture())
    struct.pack_into("<q", image, _DYNAMIC + 32, tag)
    assert "Unresolved library: libone.so" in inspect(bytes(image)).unknowns

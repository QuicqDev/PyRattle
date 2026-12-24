import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pyrattl.runtime_dependencies import (
    ElfInspectionError,
    inspect_runtime_dependencies,
)


def elf_fixture(
    *, needed=("libc.so.6", "libm.so.6"), interpreter="/lib64/ld-linux-x86-64.so.2"
) -> bytes:
    """Make a tiny ELF image containing only the metadata under test."""
    phoff, phsize, phnum = 64, 56, 3
    load_offset, load_address = 0x200, 0x400000
    interp = interpreter.encode() + b"\0"
    names = b"\0" + b"\0".join(name.encode() for name in needed) + b"\0"
    dyn_names = [1]
    cursor = 1
    for name in needed:
        dyn_names.append(cursor)
        cursor += len(name) + 1
    dynamic = bytearray()
    dynamic += struct.pack("<qQ", 5, load_address + 0x300)
    dynamic += struct.pack("<qQ", 10, len(names))
    for offset in dyn_names[1:]:
        dynamic += struct.pack("<qQ", 1, offset)
    dynamic += struct.pack("<qQ", 14, dyn_names[1])
    dynamic += struct.pack("<qQ", 29, dyn_names[1])
    dynamic += struct.pack("<qQ", 0, 0)
    image = bytearray(0x300 + len(dynamic) + len(names))
    image[0:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHIQQQ", image, 16, 3, 62, 1, load_address, phoff, 0)
    struct.pack_into("<5H", image, 52, 64, phsize, phnum, 0, 0)
    # PT_LOAD maps all file-backed metadata into virtual addresses.
    struct.pack_into(
        "<II6Q", image, phoff, 1, 4, 0, load_address, 0, len(image), len(image), 0x1000
    )
    struct.pack_into(
        "<II6Q",
        image,
        phoff + phsize,
        3,
        4,
        load_offset,
        load_address + load_offset,
        0,
        len(interp),
        len(interp),
        1,
    )
    struct.pack_into(
        "<II6Q",
        image,
        phoff + phsize * 2,
        2,
        4,
        0x180,
        load_address + 0x180,
        0,
        len(dynamic),
        len(dynamic),
        8,
    )
    image[load_offset : load_offset + len(interp)] = interp
    image[0x180 : 0x180 + len(dynamic)] = dynamic
    image[0x300 : 0x300 + len(names)] = names
    return bytes(image)


class RuntimeDependencyTests(unittest.TestCase):
    def write(self, content: bytes) -> Path:
        with tempfile.NamedTemporaryFile(delete=False) as temp:
            temp.write(content)
            path = Path(temp.name)
        self.addCleanup(path.unlink)
        return path

    def test_reads_interpreter_and_needed_without_running_file(self) -> None:
        path = self.write(elf_fixture())
        with patch("subprocess.run", side_effect=AssertionError("must not execute")):
            report = inspect_runtime_dependencies(path)
        self.assertEqual(report.interpreter, "/lib64/ld-linux-x86-64.so.2")
        self.assertEqual(report.needed, ("libc.so.6", "libm.so.6"))
        self.assertEqual(report.machine, "x86_64")
        self.assertEqual(report.bytes, len(elf_fixture()))
        self.assertEqual(report.runpaths, ("libc.so.6",))
        self.assertIsInstance(report.versions, tuple)
        self.assertIsInstance(report.unknowns, tuple)
        self.assertEqual(report.soname, "libc.so.6")
        self.assertEqual(report.runpath, "libc.so.6")

    def test_rejects_truncated_and_unbounded_metadata(self) -> None:
        with self.assertRaises(ElfInspectionError):
            inspect_runtime_dependencies(self.write(elf_fixture()[:80]))
        huge = bytearray(elf_fixture())
        struct.pack_into("<Q", huge, 0x180 + 8, 2 * 1024 * 1024)
        with self.assertRaises(ElfInspectionError):
            inspect_runtime_dependencies(self.write(bytes(huge)))

    def test_rejects_needed_without_string_table(self) -> None:
        image = bytearray(elf_fixture())
        struct.pack_into("<q", image, 0x180, 12)
        with self.assertRaisesRegex(ElfInspectionError, "DT_NEEDED"):
            inspect_runtime_dependencies(self.write(bytes(image)))

    def test_rejects_unsupported_machine_and_bad_dynamic_offset(self) -> None:
        image = bytearray(elf_fixture())
        struct.pack_into("<H", image, 18, 183)
        with self.assertRaisesRegex(ElfInspectionError, "machine"):
            inspect_runtime_dependencies(self.write(bytes(image)))
        image = bytearray(elf_fixture())
        struct.pack_into("<Q", image, 0x180 + 8, 0x900000)
        with self.assertRaises(ElfInspectionError):
            inspect_runtime_dependencies(self.write(bytes(image)))

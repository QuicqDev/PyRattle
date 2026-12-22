import io
import json
import shutil
import sys
import unittest
from pathlib import Path
from typing import BinaryIO

# Isolated wheel tests omit the checkout from sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from protocol.fragmentation import check as harness
finally:
    sys.path.pop(0)


def serve(reader: BinaryIO, writer: BinaryIO) -> int:
    data = b"".join(iter(lambda: reader.read(4096), b""))
    try:
        if not data.endswith(b"\n"):
            raise ValueError
        _, text = json.loads(data.decode())
        response = [1, "ok", len(text.encode())]
    except ValueError:
        response = [1, "error", "invalid_request"]
    writer.write(json.dumps(response, separators=(",", ":")).encode() + b"\n")
    return 0


class FragmentationTests(unittest.TestCase):
    def test_schedules(self):
        data = "雪🙂\r\n".encode()
        cases = list(harness.schedules(data))
        self.assertEqual(cases[0], (data,))
        self.assertEqual(cases[1], tuple(bytes([b]) for b in data))
        self.assertEqual(
            [len(parts[0]) for parts in cases[2:]], list(range(1, len(data)))
        )
        for parts in cases:
            self.assertEqual(b"".join(parts), data)
        self.assertEqual(list(harness.schedules(b"")), [()])

    def test_valid_and_incomplete(self):
        for data, expected in harness.probes():
            with self.subTest(data=data):
                harness.check(harness.python_fixture(serve), data, expected)

    def test_negative_control_decodes_each_read(self):
        def broken(reader: BinaryIO, writer: BinaryIO) -> int:
            text = "".join(
                chunk.decode(errors="replace")
                for chunk in iter(lambda: reader.read(4096), b"")
            )
            return serve(io.BytesIO(text.encode()), writer)

        data, expected = next(harness.probes())
        fixture = harness.python_fixture(broken)
        self.assertEqual(harness.decoded(fixture((data,))), harness.decoded(expected))
        with self.assertRaisesRegex(AssertionError, ", expected "):
            harness.check(fixture, data, expected)

    def test_detects_exit_only_change(self):
        with self.assertRaisesRegex(AssertionError, ", expected "):
            harness.check(lambda parts: (b"1\n", len(parts) - 1), b"ab", (b"1\n", 0))

    def test_requires_eof(self):
        with self.assertRaisesRegex(AssertionError, "unexpected reads"):
            harness.python_fixture(lambda reader, writer: 0)((b"a",))

    @unittest.skipUnless(
        sys.platform == "linux" and shutil.which("strace"), "requires Linux strace"
    )
    def test_executable_read_trace(self):
        script = "import os; print(sum(map(len, iter(lambda: os.read(0, 64), b''))))"
        fixture = harness.executable_fixture([sys.executable, "-I", "-S", "-c", script])
        self.assertEqual(fixture((b"a", b"bc")), (b"3\n", 0))
        with self.assertRaisesRegex(AssertionError, "unexpected stdin reads"):
            fixture((b"a" * 65,))

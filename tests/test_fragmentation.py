import io
import json
import shutil
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import BinaryIO
from unittest.mock import patch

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

    def test_missing_shared_cases_fail(self):
        protocol = Path(__file__).resolve().parents[1] / "protocol"
        error = io.StringIO()
        with (
            patch.object(sys, "argv", ["check", "--protocol", str(protocol)]),
            patch.object(Path, "read_text", return_value="[]"),
            redirect_stderr(error),
            self.assertRaises(SystemExit) as raised,
        ):
            harness.main()
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("no short successful requests", error.getvalue())

    def test_live_options_require_executable_and_tracer(self):
        for options, message in (
            (["--show-reads"], "requires --rattle"),
            (["--rattle", "byte_count"], "absolute path"),
            (["--rattle", sys.executable], "requires Linux and strace"),
        ):
            error = io.StringIO()
            with (
                self.subTest(options=options),
                patch.object(sys, "argv", ["check", "--protocol", ".", *options]),
                patch.object(shutil, "which", return_value=None),
                redirect_stderr(error),
                self.assertRaises(SystemExit) as raised,
            ):
                harness.main()
            self.assertEqual(raised.exception.code, 2)
            self.assertIn(message, error.getvalue())

    @unittest.skipUnless(
        sys.platform == "linux" and shutil.which("strace"), "requires Linux strace"
    )
    def test_executable_read_trace(self):
        script = "import os; print(sum(map(len, iter(lambda: os.read(0, 64), b''))))"
        command = [sys.executable, "-I", "-S", "-c"]
        fixture = harness.executable_fixture([*command, script], show_reads=True)
        log = io.StringIO()
        with redirect_stdout(log):
            self.assertEqual(fixture((b"a", b"bc")), (b"3\n", 0))
        self.assertIn("stdin=b'abc' reads=[1, 2, 0] exit=0", log.getvalue())
        noisy = harness.executable_fixture(
            [*command, script + "; os.write(2, b'oops')"]
        )
        with self.assertRaisesRegex(AssertionError, "unexpected stderr.*oops"):
            noisy((b"a",))
        with self.assertRaisesRegex(AssertionError, "unexpected stdin reads"):
            fixture((b"a" * 65,))

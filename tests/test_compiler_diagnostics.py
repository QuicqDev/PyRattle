import subprocess
import sys
import unittest

from pyrattl.compiler_diagnostics import Diagnostic, parse_diagnostics


class CompilerDiagnosticsTests(unittest.TestCase):
    def test_failed_tool(self) -> None:
        stderr = (
            b"error: expected a name\n --> src/main.rt:4:5\n  |\n4 | let =\n  |     ^\n\n"
            b"error: expected one source file\nfound 2 errors\n"
        )
        command = [
            sys.executable,
            "-c",
            (
                "import sys; sys.stdout.buffer.write(b'partial'); "
                f"sys.stderr.buffer.write({stderr!r}); sys.exit(2)"
            ),
        ]
        result = subprocess.run(command, capture_output=True, check=False)
        first, second = parse_diagnostics(result.stderr)
        self.assertEqual(result.args, command)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"partial")
        self.assertEqual(first.raw + second.raw, stderr)
        self.assertEqual(
            first,
            Diagnostic(first.raw, "expected a name", "error", "src/main.rt", 4, 5),
        )
        self.assertEqual(
            second, Diagnostic(second.raw, "expected one source file", "error")
        )

    def test_related_locations(self) -> None:
        for phrase in (
            "the borrow is",
            "the move is",
            "the value is",
            "in the macro call",
        ):
            with self.subTest(phrase=phrase):
                path = "C:\\work dir\\café.rt"
                stderr = (
                    f"error: moved\r\n  --> {path}:12:8\r\n"
                    f"note: {phrase} at lib.rt:1:2\r\nnote: you may mean `other`"
                ).encode()
                error, note, hint = parse_diagnostics(stderr)
                self.assertEqual(error.path, path)
                self.assertEqual((error.line, error.column), (12, 8))
                self.assertEqual(
                    note,
                    Diagnostic(
                        note.raw, f"{phrase} at lib.rt:1:2", "note", "lib.rt", 1, 2
                    ),
                )
                self.assertEqual(
                    hint, Diagnostic(hint.raw, "you may mean `other`", "note")
                )
                self.assertEqual(error.raw + note.raw + hint.raw, stderr)

    def test_unknown_and_malformed_output(self) -> None:
        self.assertEqual(parse_diagnostics(b""), ())
        unknown = b'{"error":"unknown"}\nerror: \n\xff\x00\n'
        (fallback,) = parse_diagnostics(unknown)
        self.assertEqual(
            fallback, Diagnostic(unknown, unknown.decode(errors="replace"))
        )
        raw = b"error: bad \xff\n 1 | error: fake\n --> later.rt:2:3"
        prefix, error = parse_diagnostics(unknown + raw)
        self.assertEqual(prefix, fallback)
        self.assertEqual(error, Diagnostic(raw, "bad \ufffd", "error"))

    def test_reject_unsafe_or_incomplete_locations(self) -> None:
        for location in (
            b":1:2",
            b"file.rt:1",
            b"file.rt:0:2",
            b"file.rt:-1:2",
            b"file.rt:1:2 trailing",
            b"file.rt:1:" + b"9" * 5000,
            b"file.rt:\xd9\xa1:2",
            b"\xff.rt:1:2",
            b"\x1b[31mfile.rt:1:2",
        ):
            with self.subTest(location=location[:30]):
                raw = b"error: bad\n --> " + location
                self.assertEqual(
                    parse_diagnostics(raw), (Diagnostic(raw, "bad", "error"),)
                )

    def test_compatible_severity_and_code_are_preserved(self) -> None:
        stderr = (
            b"warning[Wunused]: unused value\n"
            b" --> src/main.rt:2:7\n"
            b"help: remove it\n"
            b"note: this is informational\n"
        )
        warning, help_item, note = parse_diagnostics(stderr)
        self.assertEqual(
            warning,
            Diagnostic(
                warning.raw,
                "unused value",
                "warning",
                "src/main.rt",
                2,
                7,
                "Wunused",
            ),
        )
        self.assertEqual(help_item, Diagnostic(help_item.raw, "remove it", "help"))
        self.assertEqual(
            note, Diagnostic(note.raw, "this is informational", "note")
        )
        self.assertEqual(warning.raw + help_item.raw + note.raw, stderr)

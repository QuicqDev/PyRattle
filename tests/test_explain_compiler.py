import unittest
from dataclasses import replace

from pyrattl.compiler_diagnostics import Diagnostic, parse_diagnostics
from pyrattl.explain_catalog import hint
from pyrattl.explain_compiler import compiler_hint


class CompilerHintTests(unittest.TestCase):
    def test_exported_hint_ids_resolve_in_catalog(self) -> None:
        for identifier in (
            "syntax.name",
            "invocation.source_count",
            "proof.failed",
            "proof.incomplete",
            "proof.mode_unknown",
            "proof.review",
            "proof.verified",
            "evidence.conditional_mir",
            "evidence.outputs",
            "evidence.review",
            "evidence.unbound",
            "evidence.unreadable",
        ):
            with self.subTest(identifier=identifier):
                self.assertEqual(hint(identifier).id, identifier)

    def test_exact_headers(self) -> None:
        stderr = (
            b"error: expected a name\r\n --> private.rt:4:5\r\n"
            b"4 | error: expected one source file\xff\r\n"
            b"error: expected one source file"
        )
        syntax, invocation = parse_diagnostics(stderr)
        self.assertEqual(
            compiler_hint(syntax), replace(hint("compiler.syntax"), id="syntax.name")
        )
        self.assertEqual(
            compiler_hint(invocation),
            replace(hint("compiler.invocation"), id="invocation.source_count"),
        )
        self.assertIsNone(syntax.code)
        self.assertEqual(syntax.raw + invocation.raw, stderr)

    def test_existing_code_is_preserved(self) -> None:
        (record,) = parse_diagnostics(b"error: expected a name\n")
        coded = replace(record, code="E001")
        self.assertEqual(compiler_hint(coded).id, "syntax.name")
        self.assertEqual(coded.code, "E001")

    def test_spoofed_header(self) -> None:
        for raw in (
            b"error: other\n4 | error: expected a name\n",
            b"    error: expected one source file\n",
            b"note: expected a name\n",
            b"note: expected one source file\n",
            b"error: expected a name here\n",
            b"error: expected one source file \n",
            b"error: Expected a name\n",
            b"error: expected a name\rprivate\n",
            b"error: expected one source file\xff\n",
        ):
            with self.subTest(raw=raw):
                (record,) = parse_diagnostics(raw)
                self.assertEqual(compiler_hint(record), hint("unknown"))
                self.assertEqual(record.raw, raw)

    def test_spoofed_header_disagrees_with_fields(self) -> None:
        raw = b"error: expected a name\n"
        for record in (
            Diagnostic(raw, "expected a name", "note"),
            Diagnostic(raw, "expected one source file", "error"),
            Diagnostic(b"error: expected a name\xff\n", "expected a name", "error"),
        ):
            with self.subTest(record=record):
                self.assertEqual(compiler_hint(record), hint("unknown"))

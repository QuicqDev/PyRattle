"""Source-only tests. No Rattle installation or build outputs required."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from pyrattl.contracts import ContractClause, ContractReport, inspect_contracts


class ContractTests(TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "example.rt"

    def inspect(self, source: str) -> ContractReport:
        self.path.write_bytes(source.encode())
        return inspect_contracts(str(self.path))

    def test_pinned_signatures(self) -> None:
        # Adapted from syntax/src/parser.rt and kept_contracts/src/lib.rt.
        report = self.inspect(
            "pub fn parse_file(text: &str) -> File<'_>\r\n"
            "    ensures value { length text.now ≤ MAX_FILE_BYTES → IsFile text.now result }\r\n"
            "{}\r\n"
            "pub trait Gauge {\n"
            "    ghost limit: { ℕ } = { 256 };\n"
            "    fn read(&self) -> u8\n"
            "        ensures { result < limit };\n"
            "}\n"
            "pub async fn by_pointer(step: fn(u8) -> u8) -> u8\n"
            "    requires { step-fn.pre step 1 }\n"
            "{ step(1) }"
        )
        self.assertEqual(report.status, "present")
        self.assertEqual(report.source, self.path)
        self.assertEqual(report.provenance, "source")
        self.assertIsNone(report.target)
        self.assertEqual(
            report.clauses,
            (
                ContractClause(
                    "parse_file",
                    "ensures",
                    "ensures value { length text.now ≤ MAX_FILE_BYTES → IsFile text.now result }",
                    2,
                    5,
                ),
                ContractClause("read", "ensures", "ensures { result < limit }", 7, 9),
                ContractClause(
                    "by_pointer", "requires", "requires { step-fn.pre step 1 }", 10, 5
                ),
            ),
        )

    def test_contextual_words_in_types(self) -> None:
        report = self.inspect(
            "fn f<T>() -> Option<spec> where T: for<'a> Fn(&'a str) ensures { p } {}"
        )
        self.assertEqual(report.status, "present")
        self.assertEqual([c.kind for c in report.clauses], ["ensures"])

    def test_signature_forms_in_order(self) -> None:
        clauses = [
            "ghost n: { ℕ }",
            'for "x" { a }',
            "requires* ok { p }",
            "ensures* { q }",
            "always io { a }",
            "canceled { b }",
            "panics_only_if { AnttMayPanic }",
            "spec rows { c }",
            "total_if { d }",
        ]
        report = self.inspect(
            "impl<T> X<T> { fn f<'a>(x: &'a T) where T: Drop\n"
            + "\n".join(clauses)
            + " {} }"
        )
        self.assertEqual(report.status, "present")
        self.assertEqual([c.text for c in report.clauses], clauses)

    def test_comments_literals_and_non_signature_contexts(self) -> None:
        report = self.inspect(r"""
// fn fake() requires { no }
/* nested /* */ fn fake() ensures { no } */
const S: &str = "escaped \" fn fake() requires { no }";
const R: &str = r##" " # fn fake() ensures { no } "##;
ghost { -- }
    requires { no } };
example! { fn fake() requires { no } {} }
fn f<'a>(x: &'a str) {
    let bytes = br#" " } fn fake() requires { no } "#;
    let c = b'}';
    let q = '\'';
    let s = "ensures { no }";
}
""")
        self.assertEqual(report.status, "empty")
        self.assertFalse(report.clauses)

    def test_antt_lexing_and_unicode_columns(self) -> None:
        clause = """requires /* } */ p {
  -- } ensures { false }
  {- } {- { -} -} record x { a = "}" } ≡ «}» b'}'
}"""
        report = self.inspect("fn f() /* λ */ " + clause + " ensures { q } {}")
        self.assertEqual(report.status, "present")
        self.assertEqual(
            report.clauses,
            (
                ContractClause("f", "requires", clause, 1, 16),
                ContractClause("f", "ensures", "ensures { q }", 4, 3),
            ),
        )

    def test_partial_preserves_only_finished_clauses(self) -> None:
        for tail in (
            "requires(x)",
            "ensures {",
            "ensures { {- }",
            'ensures { "}',
            "/*",
            'r#"x"',
            "unknown { x }",
            "{ ( }",
        ):
            with self.subTest(tail=tail):
                report = self.inspect("fn f() requires { p } " + tail)
                self.assertEqual(report.status, "partial")
                self.assertTrue(report.reason)
                self.assertEqual([c.text for c in report.clauses], ["requires { p }"])
        self.assertEqual(self.inspect("fn f() requires x;").status, "partial")

    def test_bounds(self) -> None:
        for source in (
            " " * (2**20 + 1),
            "fn f() " + "requires { x } " * 4097,
            "fn f() requires " + "{" * 257 + "}" * 257 + " {}",
        ):
            report = self.inspect(source)
            self.assertEqual(report.status, "partial")
            self.assertIn("limit", report.reason or "")
            self.assertLessEqual(len(report.clauses), 4096)

    def test_statuses_without_tools(self) -> None:
        with patch("subprocess.Popen", side_effect=AssertionError):
            self.assertEqual(inspect_contracts(self.path).status, "unavailable")
            self.assertEqual(self.inspect("").status, "empty")
            self.assertEqual(self.inspect("fn main() {}").status, "empty")
            artifact = self.path.with_suffix(".bin")
            artifact.write_bytes(b"fn f() requires { p } {}")
            self.assertEqual(inspect_contracts(artifact).status, "unavailable")
            self.path.write_bytes(b"\xff")
            self.assertEqual(inspect_contracts(self.path).status, "failed")
            with patch.object(Path, "open", side_effect=PermissionError):
                self.assertEqual(inspect_contracts(self.path).status, "failed")

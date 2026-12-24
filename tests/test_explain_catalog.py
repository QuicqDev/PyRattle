import unittest

from pyrattl.explain_catalog import Hint, hint


class ExplainCatalogTests(unittest.TestCase):
    def test_known_id_returns_stable_hint(self):
        result = hint("compiler.syntax")

        self.assertEqual(
            result,
            Hint(
                "compiler.syntax",
                "The source contains a compiler-reported syntax error.",
                "Edit the reported source location, then compile the same source again.",
                "docs/compiler_diagnostics.md#reading-rattle-compiler-stderr",
            ),
        )
        self.assertIs(hint("compiler.syntax"), hint("compiler.syntax"))

    def test_unknown_id_uses_fixed_bounded_guidance(self):
        identifier = "untrusted-id-from-a-log"
        result = hint(identifier)

        self.assertEqual(result.id, "unknown")
        self.assertNotIn(identifier, repr(result))
        self.assertLessEqual(len(result.summary), 120)
        self.assertLessEqual(len(result.next_step), 160)
        self.assertEqual(
            result.next_step,
            "Review the recorded diagnostics and verify the relevant evidence before retrying.",
        )

    def test_unknown_id_does_not_reflect_long_or_control_input(self):
        identifier = "x" * 100_000 + "\x00\x1b[31m"
        result = hint(identifier)

        self.assertEqual(result.id, "unknown")
        self.assertNotIn("x" * 100, repr(result))
        self.assertNotIn("\x00", repr(result))
        self.assertNotIn("\x1b", repr(result))

    def test_hints_are_immutable(self):
        result = hint("proof.unresolved")

        with self.assertRaises(AttributeError):
            result.summary = "changed"  # ty: ignore[invalid-assignment]

    def test_catalog_entries_point_to_local_sections(self):
        for identifier in (
            "compiler.syntax",
            "compiler.invocation",
            "build.failure",
            "proof.unresolved",
            "evidence.missing",
            "signal.review",
        ):
            with self.subTest(identifier=identifier):
                result = hint(identifier)
                self.assertRegex(result.doc_anchor, r"^docs/[^#]+#[a-z0-9-]+$")


if __name__ == "__main__":
    unittest.main()

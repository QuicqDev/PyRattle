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
        result = hint("untrusted-id-from-a-log")

        self.assertEqual(result.id, "untrusted-id-from-a-log")
        self.assertNotIn("untrusted-id-from-a-log", result.summary)
        self.assertNotIn("untrusted-id-from-a-log", result.next_step)
        self.assertLessEqual(len(result.summary), 120)
        self.assertLessEqual(len(result.next_step), 160)
        self.assertEqual(
            result.next_step,
            "Review the recorded diagnostics and verify the relevant evidence before retrying.",
        )

    def test_hints_are_immutable(self):
        result = hint("proof.unresolved")

        with self.assertRaises(AttributeError):
            result.summary = "changed"  # type: ignore[misc]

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

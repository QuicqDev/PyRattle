"""Keep verification guidance aligned with the public build and proof APIs."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class VerificationDocumentationTests(unittest.TestCase):
    def test_verification_guides_are_reachable(self) -> None:
        sidebar = (ROOT / "website/sidebars.js").read_text(encoding="utf-8")
        for name, destination in (
            ("build", "proof.md#verification-acceptance-criteria"),
            ("proof", "action-record.md"),
        ):
            guide = (ROOT / f"docs/{name}.md").read_text(encoding="utf-8")
            self.assertIn(f"]({destination})", guide)
        self.assertIn("'action-record'", sidebar)

    def test_action_record_guide_requires_independent_fields_and_fixtures(self) -> None:
        text = (ROOT / "docs/action-record.md").read_text(encoding="utf-8")
        rows = {}
        for line in text.splitlines():
            if line.startswith("| "):
                name, source, availability = (
                    cell.strip() for cell in line.strip("|").split("|")
                )
                rows[name.strip("`")] = (source, availability)

        for field, origin in {
            "workspace": "Checkout service",
            "invocation": "BEP build start",
            "target": "non-aspect completion",
            "configuration": "Analysis record",
            "inputs": "Action input manifest",
            "producer": "action key",
            "validation": "RattleVerdict",
            "publication": "RattlePublish",
            "sha256": "artifact manifest",
            "scope": "Checker",
            "Verdict": "RattleVerdict",
            "Checks": "_validation",
            "Prechecked inputs": "RattleTake",
            "Cache producer": "original executor",
        }.items():
            with self.subTest(field=field):
                source, availability = rows[field]
                self.assertIn(origin, source)
                status = "available" if field == "invocation" else "unavailable"
                self.assertIn(status, availability.lower().replace(".", "").split())

        for fixture in ("proved", "cached", "substituted"):
            self.assertIn("`indeterminate`", rows[fixture][1])
        self.assertIn("`stale` freshness", rows["substituted"][1])
        self.assertIn("`skipped`", rows["unproved"][1])
        self.assertIn("without opt-in", rows["unproved"][1])

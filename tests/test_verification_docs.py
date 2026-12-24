"""Keep verification guidance aligned with the public build and proof APIs."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class VerificationDocumentationTests(unittest.TestCase):
    def test_build_guide_does_not_treat_a_successful_build_as_verified(self) -> None:
        text = (ROOT / "docs/build.md").read_text(encoding="utf-8")
        self.assertIn("A successful build alone establishes no proof status", text)
        self.assertIn('report.verdict == "verified"', text)
        self.assertIn("`fresh` assumptions evidence", text)
        self.assertIn("unattested successful build is `indeterminate`", text)

    def test_proof_guide_lists_independent_verification_criteria(self) -> None:
        text = (ROOT / "docs/proof.md").read_text(encoding="utf-8")
        section = text.split("## Verification acceptance criteria", 1)[1].split(
            "## Interpret the verdict", 1
        )[0]
        for criterion in (
            "`report.verdict` is the explicit value `verified`",
            "same invocation,\n  target",
            "independently recorded content digests",
            "exact source\n  inputs, toolchain, configuration, options and requested scope",
            "cache hits",
        ):
            self.assertIn(criterion, section)
        self.assertIn(
            '`freshness == "fresh"` describes the assumptions file only', section
        )
        self.assertIn("no local build path independently establishes", section)

    def test_action_record_guide_requires_independent_fields_and_fixtures(self) -> None:
        text = (ROOT / "docs/action-record.md").read_text(encoding="utf-8")
        for field in (
            "workspace",
            "invocation",
            "target",
            "configuration",
            "inputs",
            "producer",
            "validation",
            "publication",
            "sha256",
            "scope",
        ):
            self.assertIn(f"`{field}`", text)
        for fixture in ("proved", "unproved", "cached", "substituted"):
            self.assertIn(f"`{fixture}`", text)
        self.assertIn("fake Bazel tool prints `verified`", text)
        self.assertIn("trusted-source mapping", text)
        self.assertIn("indeterminate", text)

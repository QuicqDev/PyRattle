"""Keep the versioned PyPI badge synchronized with project metadata."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BADGE_COLOR = "ea7233"
BADGE_PREFIX = "https://img.shields.io/badge/pypi-"


def shields_unescape(value: str) -> str:
    """Decode Shields' doubled separators in a path component."""
    result: list[str] = []
    index = 0
    while index < len(value):
        if value[index : index + 2] in ("--", "__"):
            result.append(value[index])
            index += 2
        else:
            result.append(value[index])
            index += 1
    return "".join(result)


class ReadmeBadgeTests(unittest.TestCase):
    def test_badge_version_matches_project_version(self) -> None:
        project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(
            r"(?ms)^\[project\]\s+.*?^version\s*=\s*[\"]([^\"]+)[\"]", project
        )
        self.assertIsNotNone(match, "pyproject.toml is missing project.version")
        assert match is not None
        version = match.group(1)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        match = re.search(
            rf'<img src="({re.escape(BADGE_PREFIX)}[^"/]+-{BADGE_COLOR})" '
            r'alt="([^"]+)">',
            readme,
        )
        self.assertIsNotNone(match, "README is missing the fixed PyPI badge")
        assert match is not None
        encoded = match.group(1)[len(BADGE_PREFIX) : -len(f"-{BADGE_COLOR}")]
        self.assertEqual(shields_unescape(encoded), f"v{version}")
        self.assertEqual(match.group(2), f"PyPI v{version}")

    def test_shields_unescape_handles_prerelease_separators(self) -> None:
        for encoded, expected in (
            ("v0.2.0--rc.1", "v0.2.0-rc.1"),
            ("v1.0.0__dev.2", "v1.0.0_dev.2"),
            ("v1.0.0--rc.1__dev", "v1.0.0-rc.1_dev"),
        ):
            with self.subTest(encoded=encoded):
                self.assertEqual(shields_unescape(encoded), expected)

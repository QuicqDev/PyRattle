"""Check Pages Markdown routes without building the JavaScript site."""

import re
import runpy
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://quicqdev.github.io/PyRattle/"


class MarkdownTests(unittest.TestCase):
    def test_standalone_guides(self):
        build = runpy.run_path(str(ROOT / "website/scripts/build_api.py"))
        revision = "a" * 40
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            docs = root / "docs"
            docs.mkdir()
            (root / "protocol").mkdir()
            (docs / "old.md").touch()
            build["build_markdown"](root, revision)
            (docs / "old.md").unlink()
            (docs / "agents.md").write_text(
                "[Start](start-here.md#run) [API](api/README.md)\n"
                "[File](../README.md#quickstart) [Directory](../protocol)\n"
                "Run `python ../example.py` with 雪.\n",
                encoding="utf-8",
            )
            build["build_markdown"](root, revision)
            output = root / "website/static/markdown"
            self.assertFalse((output / "old.md").exists())
            page = (output / "agents.md").read_text(encoding="utf-8")
            base = SITE + "markdown/agents.md"
            repo = "https://github.com/QuicqDev/PyRattle/"
            self.assertEqual(
                [urljoin(base, link) for link in re.findall(r"\]\(([^)]+)\)", page)],
                [
                    SITE + "markdown/start-here.md#run",
                    SITE + "api/",
                    repo + f"blob/{revision}/README.md#quickstart",
                    repo + f"tree/{revision}/protocol",
                ],
            )
            self.assertIn("Run `python ../example.py` with 雪.", page)

    def test_agent_index(self):
        index = (ROOT / "website/static/llms.txt").read_text(encoding="utf-8")
        targets = re.findall(r"\]\(([^)]+)\)", index)
        for name in ("start-here", "developers", "agents"):
            self.assertIn(SITE + f"markdown/{name}.md", targets)
        self.assertIn(SITE + "api/", targets)
        self.assertIn(SITE + "revision.txt", targets)
        for target in targets:
            self.assertTrue(target.startswith(SITE), target)

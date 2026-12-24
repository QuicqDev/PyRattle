"""Run the guides' Python examples with the installed wheel, without setup."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


class GuideExamples(unittest.TestCase):
    def check_example(self, code: str, expected: str) -> None:
        result = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-c", code],
            check=False,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, expected + "\n")

    @unittest.skipUnless(os.access("/bin/cat", os.X_OK), "requires /bin/cat")
    def test_start_here(self) -> None:
        guide = (DOCS / "start-here.md").read_text(encoding="utf-8")
        # Only the inner child script, never the surrounding venv and pip setup.
        code = guide.split('"-c", """', 1)[1].split('"""', 1)[0]
        expected = guide.split("```text\n", 1)[1].splitlines()[1]
        self.check_example(code, expected)

    def test_agent_json_echo(self) -> None:
        guide = (DOCS / "agents.md").read_text(encoding="utf-8")
        code = guide.split("python -I -X utf8 - <<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        expected = guide.split("Expect exit 0 and one line, `", 1)[1].split("`", 1)[0]
        self.check_example(code, expected)

    def test_first_run_transport_tutorial(self) -> None:
        guide = (DOCS / "first-run.md").read_text(encoding="utf-8")
        code = guide.split("```python\n", 1)[1].split("\n```", 1)[0]
        self.check_example(code, "Hello, 雪!\nMontréal ['json-argv']")
        self.assertIn("run_bytes", guide)
        self.assertIn("Path(sys.executable).resolve()", guide)
        self.assertIn("transport reference check", guide)
        self.assertIn("does not compile a Rattle program", guide)

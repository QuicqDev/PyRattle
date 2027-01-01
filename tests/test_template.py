"""Build the generated starter and reference using the installed wheel."""

import re
import shlex
import shutil
import subprocess
import sys
import unittest
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import pyrattl

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "docs" / "api"


def python(
    cwd: Path, *args: str, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-X", "utf8", *args],
        cwd=cwd,
        check=check,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )


class TemplateTests(unittest.TestCase):
    def test_installed_starter_matches_sources(self) -> None:
        package = Path(pyrattl.__file__).resolve().parent
        if package == ROOT / "src" / "pyrattl":
            self.skipTest(
                "Source checkout or editable install lacks wheel-only starter files"
            )
        installed = package / "_template"
        names = {
            "README.md",
            "main.py",
            "BUILD.bazel",
            "MODULE.bazel",
            ".bazelversion",
            "src/main.rt",
        }
        self.assertEqual(
            {
                path.relative_to(installed).as_posix()
                for path in installed.rglob("*")
                if path.is_file() and "__pycache__" not in path.parts
            },
            names,
        )
        for name in names:
            self.assertEqual(
                (installed / name).read_bytes(),
                (ROOT / "templates" / "starter" / name).read_bytes(),
                name,
            )

    def test_generated_readme_quickstart(self) -> None:
        with TemporaryDirectory() as directory:
            work = Path(directory)
            python(work, "-m", "pyrattl", "init", "demo")
            project = work / "demo"
            guide = (project / "README.md").read_text(encoding="utf-8")
            command = guide.split("```sh\n", 1)[1].split("```", 1)[0]
            args = shlex.split(command)
            self.assertEqual(args, ["python", "-I", "main.py", "--message", "Hello"])
            result = python(project, *args[2:])
            self.assertEqual(result.stdout, "Hello\n")
            self.assertEqual(result.stderr, "")

    def test_build_and_run_initialized_starter(self) -> None:
        with TemporaryDirectory() as directory:
            work = Path(directory)
            python(work, "-m", "pyrattl", "init", "demo")
            project = work / "demo"
            for name in ("src/main.rt", "BUILD.bazel", "MODULE.bazel", ".bazelversion"):
                self.assertTrue((project / name).is_file(), name)
            python(project, "-m", "zipapp", ".", "-m", "main:main", "-o", "../echo.pyz")
            shutil.rmtree(project)
            message = "Hello, 雪 & $HOME"
            result = python(work, "echo.pyz", "--message", message)
            self.assertEqual(result.stdout, message + "\n")
            self.assertEqual(result.stderr, "")

            # As the explicit binary, Python runs the message as a script path.
            script = work / "fixture.py"
            script.write_text("import sys; print(sys.argv[0])", encoding="utf-8")
            result = python(work, "echo.pyz", sys.executable, "--message", str(script))
            self.assertEqual(result.stdout, str(script) + "\n")
            script.write_text("print('wrong reply')", encoding="utf-8")
            failed = python(
                work, "echo.pyz", sys.executable, "--message", str(script), check=False
            )
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("Unexpected echo", failed.stderr)

    def test_versioned_reference(self) -> None:
        with TemporaryDirectory() as directory:
            work = Path(directory)
            generator = str(API / "generate.py")
            revisions = ("a" * 40, "b" * 40)
            site = work / "site"
            (site / ("c" * 40)).mkdir(parents=True)
            (site / "other").mkdir()
            (site / "other" / "index.html").touch()
            python(work, generator, revisions[0], "site")
            archived = site / revisions[0] / "index.html"
            previous = archived.read_text(encoding="utf-8")
            previous = re.sub(
                r"Wheel metadata reports pyrattl \S+",
                "Wheel metadata reports pyrattl 0.0.1.",
                previous,
            )
            archived.write_text(previous, encoding="utf-8")
            python(work, generator, revisions[1], "site")
            self.assertEqual(archived.read_text(encoding="utf-8"), previous)
            index = (site / "index.html").read_text(encoding="utf-8")
            self.assertEqual(
                re.findall(r'href="([^"]+)"', index),
                [f"{revision}/index.html" for revision in reversed(revisions)],
            )
            self.assertIn("PyPI 0.0.1", index)
            self.assertIn("Search current API", index)
            self.assertIn("Search archived API", index)
            self.assertIn("prefers-color-scheme: dark", index)
            self.assertIn(
                "Archived checkout</strong> · Wheel metadata: pyrattl 0.0.1", index
            )
            self.assertIn(
                f"Current checkout</strong> · Wheel metadata: pyrattl {version('pyrattl')}",
                index,
            )
            self.assertIn(
                '"1 result"',
                (site / revisions[1] / "index.html").read_text(encoding="utf-8"),
            )
            for revision in revisions:
                page = work / "site" / revision / "index.html"
                html = page.read_text(encoding="utf-8")
                self.assertIn(revision, html)
                self.assertIn('href="../index.html"', html)
                self.assertIn('type="search"', html)
                self.assertIn("stdout_limit", html)
                self.assertIn("prefers-color-scheme: dark", html)
                self.assertNotIn("{{styles}}", html)
                ids = re.findall(r'<article id="([^"]+)">', html)
                self.assertEqual(len(ids), len(set(ids)))
                self.assertCountEqual(re.findall(r'href="#([^"]+)"', html), ids)
                for name in pyrattl.__all__:
                    self.assertIn(f"pyrattl.{name}", ids)
                self.assertIn("pyrattl.Program.run_json", ids)
                self.assertIn("pyrattl.Project.build", ids)
                self.assertIn("pyrattl.asyncio_bridge.run_json", ids)
                self.assertIn("pyrattl.incremental.IncrementalTrials.compare", ids)
                self.assertIn("pyrattl.compiler.compile_binary", ids)
            failed = python(work, generator, "../other", "site", check=False)
            self.assertNotEqual(failed.returncode, 0)
            self.assertFalse((work / "other").exists())

    def test_guide_links(self) -> None:
        guide = (API / "README.md").read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)]+)\)", guide):
            self.assertTrue((API / target).is_file(), target)

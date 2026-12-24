"""Offline CLI checks with synthetic local tools and Bazel event streams."""

import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_project_regression import BAZEL

from pyrattl import cli


class CommandTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory(prefix="private-token ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def invoke(self, expected: int, *args: str) -> str:
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            try:
                status = cli.main(args)
            except SystemExit as exc:
                status = exc.code
        text = output.getvalue()
        self.assertNotIn("private-token", text)
        self.assertNotIn(str(self.root), text)
        self.assertEqual(status, expected, text)
        return text

    def test_entry_point(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "pyrattl", "--help"],
            cwd=self.root,
            env={
                **os.environ,
                "PYTHONPATH": str(Path(cli.__file__).resolve().parents[1]),
            },
            capture_output=True,
            timeout=10,
            check=True,
        )
        for command in ("doctor", "init", "build", "test", "verify"):
            self.assertIn(command.encode(), result.stdout)
            self.assertIn("--help", self.invoke(0, command, "--help"))

    def test_usage_and_launch_errors(self) -> None:
        for args in (
            (),
            ("private-token",),
            ("doctor", "--probe-versions"),
            ("doctor", "--probe", "--bazel", "private-token"),
            ("build", "//:private-token"),
            ("test", "//private-token/...", "--bazel", "missing"),
            ("verify", "//:app", "--bazel", "missing", "--timeout", "private-token"),
            ("verify", "//:app", "--bazel", "missing", "--timeout", "nan"),
        ):
            with self.subTest(args=args):
                self.invoke(2, *args)
        self.invoke(1, "build", "//:app", "--bazel", str(self.root / "missing"))

    def test_specific_redacted_guidance(self) -> None:
        self.assertIn("Unknown command", self.invoke(2, "private-token"))
        self.assertIn("Unknown option", self.invoke(2, "doctor", "--private-token"))
        self.assertIn("missing: --bazel", self.invoke(2, "build", "//:private-token"))
        build = ("build", "//:private-token", "--bazel", "private-token")
        for value in ("private-token", "nan", "0", "inf"):
            self.assertIn(
                "--timeout requires", self.invoke(2, *build, "--timeout", value)
            )
        missing = str(self.root / "missing")
        self.assertIn(
            "--root directory not found", self.invoke(1, *build, "--root", missing)
        )
        self.assertIn(
            "--bazel file not found. Relative paths start at --root",
            self.invoke(1, *build, "--root", str(self.root)),
        )
        self.assertIn(
            "--rattle file not found. Relative paths start in the current directory",
            self.invoke(1, "doctor", "--rattle", missing),
        )
        self.assertIn("already exists", self.invoke(1, "init", str(self.root)))
        self.assertIn(
            "Parent directory missing", self.invoke(1, "init", missing + "/demo")
        )
        self.assertFalse(any(self.root.iterdir()))
        self.assertIn(
            "--bazel must be an executable file",
            self.invoke(1, "build", "//:app", "--bazel", str(self.root)),
        )
        file = self.root / "private-token"
        file.touch()
        self.assertIn(
            "--root must be a directory", self.invoke(1, *build, "--root", str(file))
        )
        self.assertIn("not a directory", self.invoke(1, "init", str(file / "demo")))
        self.assertIn("cannot establish verified", self.invoke(0, "verify", "--help"))
        self.assertIn("pyrattl ", self.invoke(0, "--version"))
        with patch.object(sys, "argv", [str(self.root / "pyrattl")]):
            self.assertIn("usage: pyrattl ", self.invoke(0, "--help"))

    @unittest.skipUnless(os.name == "posix", "executable scripts")
    def test_failure_without_events(self) -> None:
        self.executable(
            "bazel",
            """import sys
print("private-token")
print("ERROR: private-token", file=sys.stderr)
sys.exit(7)
""",
        )
        for command, method, message in (
            ("build", "build", "Build failed"),
            ("verify", "check", "indeterminate"),
            ("test", "test", "without producing a test report"),
        ):
            output = self.invoke(
                1,
                command,
                "//:private-token",
                "--root",
                str(self.root),
                "--bazel",
                "bazel",
            )
            self.assertIn(message, output)
            self.assertIn("exit 7", output)
            self.assertIn(f".{method}(target).command.stderr", output)

    @unittest.skipUnless(os.name == "posix", "executable scripts")
    def test_empty_stderr_without_events(self) -> None:
        options = ("//:private-token", "--root", str(self.root), "--bazel", "bazel")
        for code in (0, 7):
            self.executable(
                "bazel", f"print('private-token'); raise SystemExit({code})"
            )
            build = self.invoke(1, "build", *options)
            self.assertIn(".build(target).diagnostics", build)
            verify = self.invoke(1, "verify", *options)
            if code:
                self.assertIn(".check(target).diagnostics", verify)
            test = self.invoke(1, "test", *options)
            self.assertIn("without producing a test report", test)
            self.assertNotIn("diagnostics", test)
            for output in (build, verify, test):
                self.assertNotIn("command.stderr", output)

    def test_starter_matches_repository_template(self) -> None:
        source = Path(__file__).resolve().parents[1] / "templates" / "starter"
        destination = self.root / "demo"
        self.invoke(0, "init", str(destination))
        for name in (
            "main.py",
            "README.md",
            "BUILD.bazel",
            "MODULE.bazel",
            ".bazelversion",
            "src/main.rt",
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    (destination / name).read_bytes(), (source / name).read_bytes()
                )

    def test_init_allowlist_and_existing_destination(self) -> None:
        package = self.root / "pyrattl"
        source = package / "_template"
        (source / "src").mkdir(parents=True)
        names = {
            "main.py",
            "README.md",
            "BUILD.bazel",
            "MODULE.bazel",
            ".bazelversion",
            "src/main.rt",
        }
        destination = self.root / "demo"
        with patch.object(cli, "__file__", str(package / "cli.py")):
            self.assertIn("template", self.invoke(1, "init", str(destination)))
            self.assertFalse(destination.exists())
            for name in names | {"extra.pyc"}:
                (source / name).write_bytes(name.encode())
            cli.init(destination)
            self.assertEqual(
                {
                    p.relative_to(destination).as_posix(): p.read_bytes()
                    for p in destination.rglob("*")
                    if p.is_file()
                },
                {name: name.encode() for name in names},
            )
            (destination / "main.py").write_bytes(b"mine")
            self.invoke(1, "init", str(destination))
            self.assertEqual((destination / "main.py").read_bytes(), b"mine")
            self.invoke(0, "init", str(self.root / "other"))

    def test_missing_tools_and_host(self) -> None:
        with (
            patch.dict(os.environ, PATH=str(self.root)),
            patch("platform.machine", return_value="private-token"),
        ):
            text = self.invoke(1, "doctor", "--bazel", str(self.root))
        self.assertIn("Unsupported host", text)
        self.assertIn("bazel unusable", text)
        self.assertIn("rattle missing", text)
        self.assertIn("--antt", text)

    def executable(self, name: str, body: str) -> Path:
        path = self.root / name
        path.write_text(f"#!{sys.executable}\n" + body)
        path.chmod(0o700)
        return path

    @unittest.skipUnless(os.name == "posix", "executable scripts")
    def test_opt_in_and_redaction(self) -> None:
        marker = self.root / "ran"
        body = f"""import sys
assert sys.argv[1:] == ["--version"]
with open({str(marker)!r}, "a") as f:
    print(sys.argv[0], file=f)
print("private-token", file=sys.stderr)
"""
        rattle = self.executable("rattle", body)
        antt = self.executable(
            "antt", body + 'print("antt 1.0.0 (build private-token)")'
        )
        bazel = self.executable("bazel", body + 'print("bazel 9.3.1")')
        with (
            patch.dict(os.environ, PATH=str(self.root)),
            patch("platform.machine", return_value="x86_64"),
            patch.object(sys, "platform", "linux"),
        ):
            text = self.invoke(0, "doctor")
            self.assertIn("rattle unverified. No version flag", text)
            self.assertIn("source revision", text)
            for name in ("antt", "bazel"):
                self.assertIn(f"{name} unverified. Version not requested", text)
                self.assertIn(f"--{name} FILE --probe-versions", text)
            self.invoke(0, "doctor", "--bazel", str(bazel))
            self.assertFalse(marker.exists())
            probe = (
                "doctor",
                "--probe-versions",
                "--rattle",
                str(rattle),
                "--antt",
                str(antt),
            )
            text = self.invoke(0, *probe)
            self.assertIn("antt detected 1.0.0. Compatibility unverified", text)
            self.assertIn("bazel unverified. Version not requested", text)
            self.assertEqual(marker.read_text().splitlines(), [str(antt)])
            self.assertIn(
                "bazel detected 9.3.1. Matches the pinned version",
                self.invoke(0, *probe, "--bazel", str(bazel)),
            )
            self.executable("bazel", body + 'print("bazel 9.2.0")')
            text = self.invoke(1, *probe, "--bazel", str(bazel))
            self.assertIn("bazel incompatible (9.2.0)", text)
            self.assertIn("--bazel FILE with native Bazel 9.3.1", text)
            self.executable("bazel", body + 'print("private-token")')
            self.executable("antt", body + "sys.exit(1)")
            text = self.invoke(1, *probe, "--bazel", str(bazel))
            self.assertIn("bazel unverified. No recognized version", text)
            self.assertIn("antt unverified. No recognized version", text)
            self.assertIn("antt X.Y.Z (build STAMP)", text)

    @unittest.skipUnless(os.name == "posix", "executable scripts")
    def test_bazelisk_is_not_run(self) -> None:
        marker = self.root / "ran"
        wrapper = self.executable("bazelisk", f"open({str(marker)!r}, 'w').close()")
        link = self.root / "bazel"
        link.symlink_to(wrapper)
        text = self.invoke(1, "doctor", "--probe-versions", "--bazel", str(link))
        self.assertIn("native Bazel 9.3.1", text)
        self.assertIn("Bazelisk is skipped", text)
        self.invoke(1, "build", "//:app", "--bazel", str(link))
        self.assertFalse(marker.exists())

    @unittest.skipUnless(os.name == "posix", "executable scripts")
    def test_project_outcomes(self) -> None:
        self.executable("fake bazel", BAZEL)
        binary = self.root / "bazel-out/k8-fastbuild/bin"
        binary.mkdir(parents=True)
        (self.root / "bazel-bin").symlink_to(binary)
        program = binary / "program"
        program.write_bytes(b"fixture")
        program.chmod(0o700)
        (self.root / "outputs").write_text("program")
        (self.root / "diagnostic").write_bytes(b"private-token\xff")
        options = ("--root", str(self.root), "--bazel", "fake bazel")
        for command, scenario, code, expected, message in (
            ("build", "success", 0, 0, "Executable located"),
            ("build", "wrong-target", 0, 1, "without a confirmed executable"),
            ("build", "success", 1, 1, "Build failed"),
            ("verify", "success", 0, 1, "cannot establish verified"),
            ("verify", "success", 1, 1, "failed"),
            ("test", "success", 0, 0, "passed"),
            ("test", "cached", 0, 0, "cached"),
            ("test", "success", 3, 1, "failed"),
            ("test", "interrupted", 0, 1, "indeterminate"),
        ):
            with self.subTest(command=command, scenario=scenario, code=code):
                (self.root / "scenario").write_text(scenario)
                (self.root / "status").write_text(str(code))
                label = "//:program.tests" if command == "test" else "//:program"
                self.assertIn(message, self.invoke(expected, command, label, *options))
        self.executable("fake bazel", "import time; time.sleep(5)")
        self.assertIn(
            "timed out",
            self.invoke(1, "build", "//:program", *options, "--timeout", "0.1"),
        )

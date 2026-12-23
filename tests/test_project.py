import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pyrattl.project import Project, validate_target


class ProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def test_configuration_is_lazy_and_local(self) -> None:
        with patch("pyrattl.run_bytes") as run:
            project = Project(self.root, bazel="python", rattle=".")
            self.assertEqual(project.timeout, 300.0)
            with self.assertRaises(FileNotFoundError):
                project.invoke("bazel")
            with self.assertRaises(PermissionError):
                project.invoke("rattle")
            with self.assertRaises(ValueError):
                Project(self.root).invoke("bazel")
            run.assert_not_called()

    def test_invalid_workspace_and_timeout(self) -> None:
        with self.assertRaises(FileNotFoundError):
            Project(self.root / "missing")
        with self.assertRaises(NotADirectoryError):
            Project(sys.executable)
        for timeout in (0, -1, True, float("nan"), float("inf")):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                Project(self.root, timeout=timeout)

    def test_independent_workspaces_and_literal_arguments(self) -> None:
        cwd = Path.cwd()
        roots = [self.root / "one", self.root / "two"]
        for root in roots:
            root.mkdir()
            (root / "marker").write_bytes(root.name.encode())
        projects = [Project(root, rattle=sys.executable) for root in roots]
        args = (
            "-c",
            "import sys; sys.stdout.buffer.write(open('marker','rb').read()+sys.argv[1].encode())",
            "a b; $x",
        )
        for project, root in zip(projects, roots):
            result = project.invoke("rattle", *args)
            result.check_returncode()
            self.assertEqual(result.cwd, root)
            self.assertEqual(result.stdout, root.name.encode() + b"a b; $x")
            self.assertEqual(Path.cwd(), cwd)

    def test_failed_command_preserves_bytes(self) -> None:
        project = Project(self.root, bazel=sys.executable)
        args = (
            "-c",
            "import sys; sys.stdout.buffer.write(bytes([255])); sys.stderr.buffer.write(bytes([254])); sys.exit(9)",
        )
        result = project.invoke("bazel", *args)
        self.assertTrue(Path(result.argv[0]).samefile(sys.executable))
        self.assertEqual(result.argv[1:], args)
        with self.assertRaises(subprocess.CalledProcessError) as error:
            result.check_returncode()
        self.assertEqual(error.exception.cmd, result.argv)
        self.assertEqual(error.exception.returncode, 9)
        self.assertEqual(error.exception.stdout, b"\xff")
        self.assertEqual(error.exception.stderr, b"\xfe")

    def test_timeout_propagates(self) -> None:
        project = Project(self.root, rattle=sys.executable, timeout=0.1)
        with self.assertRaises(subprocess.TimeoutExpired):
            project.invoke("rattle", "-c", "import time; time.sleep(5)")

    @unittest.skipUnless(
        os.name == "posix", "POSIX executable permissions and symlinks"
    )
    def test_project_preserves_configured_tool_identity(self) -> None:
        real = self.root / "real"
        (real / "child").mkdir(parents=True)
        (self.root / "link").symlink_to(real / "child")
        (real / "tool").symlink_to(sys.executable)
        project = Project(self.root, bazel="link/../tool")
        result = project.invoke("bazel", "-c", "print(42)")
        self.assertTrue(Path(result.argv[0]).samefile(sys.executable))
        self.assertEqual(result.argv[0], str(real / "tool"))
        self.assertEqual(result.stdout, b"42\n")

    def test_single_target(self) -> None:
        for label in ("//:app", "//examples/zlib:codec", "//a-b/c_d:tool.v2"):
            self.assertEqual(validate_target(label), label)
        for label in (
            "",
            "app",
            ":app",
            "//app",
            "//:",
            "@repo//a:b",
            "//a//b:c",
            "//a/:b",
            "///:b",
            "//../a:b",
            "//a:.",
            "//a:b/c",
            "//a:b:c",
            "//...",
            "//a/...:b",
            "//:all",
            "//a:all-targets",
            "//a:*",
            "--flag",
            "//a:b //c:d",
            "//:b\n",
            "//a:b\x00",
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                validate_target(label)

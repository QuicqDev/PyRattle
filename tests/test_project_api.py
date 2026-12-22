import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pyrattl
from pyrattl import Project
from pyrattl.project import Project as WorkspaceProject


class ProjectApiTests(unittest.TestCase):
    def test_public_import_is_lazy(self) -> None:
        self.assertIs(Project, WorkspaceProject)
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """import sys
sys.path.insert(0, sys.argv[1])
from pyrattl import Project
Project(".")
for name in ("build", "testing", "verify", "proof", "incremental"):
    assert "pyrattl." + name not in sys.modules, name
""",
                str(Path(pyrattl.__file__).resolve().parents[1]),
            ],
            check=True,
        )

    def test_operations_delegate_to_module_functions(self) -> None:
        project = Project(".")
        target = "//example:app"
        for method, function in (
            (project.build, "pyrattl.build.build"),
            (project.test, "pyrattl.testing.test"),
            (project.check, "pyrattl.verify.verify"),
        ):
            with self.subTest(function=function), patch(function) as operation:
                self.assertIs(method(target), operation.return_value)
                operation.assert_called_once_with(project, target)

        for prefix in (None, "io-read"):
            with patch("pyrattl.incremental.check_incremental") as trial:
                result = (
                    project.check_incremental(target)
                    if prefix is None
                    else project.check_incremental(target, prefix=prefix)
                )
                self.assertIs(result, trial.return_value)
                trial.assert_called_once_with(project, target, prefix=prefix)

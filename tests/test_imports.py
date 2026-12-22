import subprocess
import sys
import unittest
from pathlib import Path

import pyrattl


class ImportTests(unittest.TestCase):
    def probe(self, code: str) -> None:
        # Exercise the same installation even when running from a source tree.
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                "import sys\nsys.path.insert(0, sys.argv[1])\nimport pyrattl\n" + code,
                str(Path(pyrattl.__file__).resolve().parents[1]),
            ],
            check=True,
            timeout=10,
        )

    def test_bridge_and_discovery_do_not_load_project(self) -> None:
        self.probe("""
assert "Project" in dir(pyrattl)
assert set(pyrattl.__all__) <= set(dir(pyrattl))
assert not hasattr(pyrattl, "Missing")
program = pyrattl.Program(sys.executable, "-c", "print('ok')", stdout_limit=64)
assert program.run(timeout=5).stdout == "ok\\n"
assert "pyrattl.project" not in sys.modules

from pyrattl import Project
from pyrattl.project import Project as WorkspaceProject
assert Project is WorkspaceProject is pyrattl.Project
assert vars(pyrattl)["Project"] is Project
assert isinstance(Project("."), WorkspaceProject)
""")

    def test_star_import_resolves_class(self) -> None:
        self.probe("""
from pyrattl import *
assert set(pyrattl.__all__) <= globals().keys()
assert Project is pyrattl.project.Project
""")

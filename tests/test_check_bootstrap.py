from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_bootstrap.py"


class BootstrapRecordTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.compiler = self.root / "build/rattle"
        self.compiler.parent.mkdir()
        self.compiler.write_bytes(b"synthetic data")
        self.compiler.chmod(0o700)
        self.digest = hashlib.sha256(self.compiler.read_bytes()).hexdigest()
        self.status = self.root / "bootstrap.status"
        self.status.write_text("0\n")
        self.log = self.root / "bootstrap.out"
        self.output = (
            "Stage 0\nStage 1\nStage 2\n  core\nStage 3\nStage 4\nStage 5\n"
            "Stages 4 and 5 are equal. The compiler is build/rattle, and no theorem covers it.\n"
            f"{self.digest}  build/rattle\n"
        )
        self.log.write_text(self.output)

    def verify(self, error: str = "") -> None:
        result = subprocess.run(
            [sys.executable, "-I", "-B", SCRIPT, self.root, self.root],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertEqual(result.stdout, "")
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, self.digest + "\n")

    def test_complete_without_execution(self) -> None:
        self.verify()

    def test_failed_or_incomplete_run(self) -> None:
        self.status.write_text("124\n")
        self.verify("did not exit successfully")
        self.status.unlink()
        self.verify("bootstrap.status")

    def test_inconsistent_log(self) -> None:
        for replacement in ("", "Stage 4\n", "Stage 2\nStage 2\n"):
            self.log.write_text(self.output.replace("Stage 2\n", replacement))
            self.verify("expected stages")
        self.log.write_text(self.output.replace("are equal", "differ"))
        self.verify("equality message")
        self.log.write_text(self.output[:-1])
        self.verify("digest mismatch")

    def test_changed_or_linked_compiler(self) -> None:
        self.compiler.write_bytes(b"changed")
        self.verify("digest mismatch")
        target = self.compiler.rename(self.root / "other")
        self.compiler.symlink_to(target)
        self.verify("regular executable")

    def test_linked_build_directory(self) -> None:
        build = self.compiler.parent
        target = build.rename(self.root / "outside")
        build.symlink_to(target, target_is_directory=True)
        self.verify("regular executable")

    def test_empty_or_non_executable_compiler(self) -> None:
        self.compiler.chmod(0o600)
        self.verify("regular executable")
        self.compiler.chmod(0o700)
        self.compiler.write_bytes(b"")
        self.verify("regular executable")

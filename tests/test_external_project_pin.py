import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.check_external_project import PINNED_REVISION, check


class ExternalProjectPinTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "rattle").mkdir()
        (self.root / "rattle/BUILD.bazel").write_bytes(b"fixture")
        self.manifest = self.root / "manifest"
        self.manifest.write_text(
            hashlib.sha256(b"fixture").hexdigest() + "  BUILD.bazel\n", encoding="ascii"
        )

    @patch("tools.check_external_project._revision")
    def test_pinned_revision_and_manifest_pass(self, revision) -> None:
        revision.return_value = PINNED_REVISION
        check(self.root, self.manifest)

    @patch("tools.check_external_project._revision", return_value="0" * 40)
    def test_wrong_revision_is_rejected(self, _revision) -> None:
        with self.assertRaisesRegex(ValueError, "HEAD differs"):
            check(self.root, self.manifest)

    @patch("tools.check_external_project._revision", return_value=PINNED_REVISION)
    def test_modified_manifest_file_is_rejected(self, _revision) -> None:
        (self.root / "rattle/BUILD.bazel").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "manifest mismatch"):
            check(self.root, self.manifest)


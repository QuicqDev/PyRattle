import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_pins", ROOT / "scripts/check_pins.py"
)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ExternalProjectPinTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "tools").mkdir()
        (self.root / "templates/starter").mkdir(parents=True)
        (self.root / "bazel").mkdir()
        (self.root / "templates/starter/.bazelversion").write_text("9.3.1\n")
        self.rule_hash = "a" * 64
        (self.root / "tools/external-project.sha256").write_text(
            self.rule_hash
            + "  bazel/rules.bzl\n"
            + self.rule_hash
            + "  bazel/proofs.bzl\n"
        )
        self._write_pins()

    def _write_pins(self) -> None:
        manifest = self.root / "tools/external-project.sha256"
        (self.root / "tools/pins.json").write_text(
            json.dumps(
                {
                    "upstream_sha": "0" * 40,
                    "bazel": "9.3.1",
                    "rule_hashes": {
                        "bazel/rules.bzl": self.rule_hash,
                        "bazel/proofs.bzl": self.rule_hash,
                    },
                    "external_manifest": hashlib.sha256(
                        manifest.read_bytes()
                    ).hexdigest(),
                }
            )
        )

    def test_repository_pins_pass(self) -> None:
        MODULE.check(self.root)

    def test_rule_tampering_is_rejected(self) -> None:
        pins = json.loads((self.root / "tools/pins.json").read_text())
        pins["rule_hashes"]["bazel/rules.bzl"] = "b" * 64
        (self.root / "tools/pins.json").write_text(json.dumps(pins))
        with self.assertRaisesRegex(ValueError, "rule hash mismatch"):
            MODULE.check(self.root)

    def test_manifest_tampering_is_rejected(self) -> None:
        (self.root / "tools/external-project.sha256").write_text("changed\n")
        with self.assertRaisesRegex(ValueError, "external manifest hash mismatch"):
            MODULE.check(self.root)

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(root / "scripts/check_pins.py"), *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )


class PinTests(unittest.TestCase):
    def test_repository_pins(self) -> None:
        result = verify(ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for name in (
            "scripts/check_pins.py",
            "tools/pins.json",
            "tools/external-project.sha256",
            "docs/support.md",
            "templates/starter/.bazelversion",
        ):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, path)
        self.manifest = self.root / "tools/external-project.sha256"
        self.path = self.root / "tools/pins.json"
        self.pins = json.loads(self.path.read_bytes())

    def reject(self, message: str, *args: str) -> None:
        result = verify(self.root, *args)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(message, result.stderr)

    def test_manifest_tamper(self) -> None:
        self.manifest.write_bytes(self.manifest.read_bytes() + b"\n")
        self.reject("manifest hash mismatch")

    def test_pin_drift(self) -> None:
        for key, value, message in (
            ("bazel", "9.3.2", "Bazel pin mismatch"),
            ("upstream_sha", "a" * 40, "revision mismatch"),
            ("rule_hashes", {}, "rule hash mismatch"),
            (
                "rule_hashes",
                {**self.pins["rule_hashes"], "bazel/rules.bzl": "0" * 64},
                "rule hash mismatch",
            ),
        ):
            with self.subTest(key=key):
                self.path.write_text(json.dumps({**self.pins, key: value}))
                self.reject(message)

    def test_inventory_coverage_even_after_rehash(self) -> None:
        lines = self.manifest.read_bytes().splitlines(keepends=True)
        for data in (
            b"".join(lines[:-1]),
            b"".join(lines + lines[:1]),
            b"".join(lines).replace(b"BUILD.bazel", b"../outside"),
        ):
            self.manifest.write_bytes(data)
            self.pins["external_manifest"] = hashlib.sha256(data).hexdigest()
            self.path.write_text(json.dumps(self.pins))
            self.reject("external manifest")

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_checkout(self) -> None:
        upstream = self.root / "checkout"
        upstream.mkdir()
        git = [
            "git",
            "-C",
            str(upstream),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgSign=false",
        ]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "commit", "--allow-empty", "-qm", "fixture"], check=True)
        args = ("--upstream", str(upstream))
        self.reject("HEAD", *args)
        revision = subprocess.check_output(
            [*git, "rev-parse", "HEAD"], text=True
        ).strip()
        support = self.root / "docs/support.md"
        support.write_bytes(
            support.read_bytes().replace(
                self.pins["upstream_sha"].encode(), revision.encode()
            )
        )
        self.pins["upstream_sha"] = revision
        entries = {}
        for line in self.manifest.read_text().splitlines():
            name = line.split()[1]
            path = upstream / "rattle" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = b"9.3.1\n" if name.endswith(".bazelversion") else name.encode()
            path.write_bytes(data)
            entries[name] = hashlib.sha256(data).hexdigest()
        (upstream / "rattle/.bazelversion").write_bytes(b"9.3.1\n")
        self.manifest.write_bytes(
            "".join(f"{digest}  {name}\n" for name, digest in entries.items()).encode()
        )
        self.pins["external_manifest"] = hashlib.sha256(
            self.manifest.read_bytes()
        ).hexdigest()
        self.pins["rule_hashes"] = {
            key: entries[key] for key in self.pins["rule_hashes"]
        }
        self.path.write_text(json.dumps(self.pins))
        result = verify(self.root, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("bazel/rules.bzl", "tests/outside/MODULE.bazel", ".bazelversion"):
            path = upstream / "rattle" / name
            original = path.read_bytes()
            path.write_bytes(b"changed")
            self.reject("source mismatch", *args)
            path.write_bytes(original)

"""Offline checks using an importable fixture package and inert file contents."""

import hashlib
import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

# Standalone sources live outside the bridge wheel during isolated discovery.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from standalone.build.manifest import Library, PayloadFile, PayloadV1
    from standalone.runtime import host
    from standalone.runtime.resource import HostSnapshot, IntegrityError, resolve
finally:
    sys.path.pop(0)

HOST: HostSnapshot = (
    "linux",
    "x86_64",
    {"AT_PLATFORM": "x86_64"},
    [host.REQUIRED_FEATURES],
    6,
)
ENTRY = "bin/tools/word_count"
PACKAGE = "_fixture_word_count"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ResourceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / "site packages" / PACKAGE
        self.binary = self.root / ENTRY
        self.data = self.root / "data/words"
        inventory = []
        for path, mode, data in (
            (self.binary, 0o755, b"stand-in"),
            (self.data, 0o644, b"two words"),
        ):
            path.parent.mkdir(parents=True)
            path.write_bytes(data)
            path.chmod(mode)
            inventory.append(
                PayloadFile(path.relative_to(self.root).as_posix(), digest(data), mode)
            )
        (self.root / "__init__.py").touch()
        self.manifest = PayloadV1(
            origin="fixture",
            revision="a" * 40,
            target="word_count",
            compiler_sha256=digest(b"compiler"),
            libraries=(Library("core.rti", digest(b"core")),),
            files=tuple(inventory),
            platform="linux-x86_64",
            proof="skipped",
            assumptions_sha256=digest(b"assumptions"),
        )
        sys.path.insert(0, str(self.root.parent))
        self.addCleanup(sys.path.pop, 0)
        self.addCleanup(sys.modules.pop, PACKAGE, None)
        cwd = base / "working"
        decoy = cwd / ENTRY
        decoy.parent.mkdir(parents=True)
        decoy.write_bytes(b"decoy")
        decoy.chmod(0o755)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(cwd)
        env = patch.dict(os.environ, PATH=str(decoy.parent))
        env.start()
        self.addCleanup(env.stop)

    def checked(self, entry=ENTRY):
        return resolve(PACKAGE, self.manifest, entry, host_snapshot=HOST)

    def test_installed_path_ignores_cwd_and_path(self):
        self.assertEqual(self.checked(), self.binary)
        self.binary.unlink()
        with self.assertRaisesRegex(IntegrityError, ENTRY):
            self.checked()

    def test_host_gate_before_package_lookup(self):
        with patch("standalone.runtime.resource.files") as lookup:
            with self.assertRaisesRegex(IntegrityError, "unsupported host"):
                resolve(PACKAGE, self.manifest, ENTRY)
            masked: HostSnapshot = ("linux", "x86_64", HOST[2], HOST[3], 2)
            with self.assertRaisesRegex(IntegrityError, "YMM"):
                resolve(PACKAGE, self.manifest, ENTRY, host_snapshot=masked)
            lookup.assert_not_called()

    def test_missing_package(self):
        with self.assertRaises(IntegrityError):
            resolve("_absent_fixture_package", self.manifest, ENTRY, host_snapshot=HOST)

    def test_only_declared_executable(self):
        for entry in ("../word_count", str(self.binary), "word_count", "data/words"):
            with self.subTest(entry=entry), self.assertRaises(IntegrityError):
                self.checked(entry)

    def test_hashes_and_missing_data(self):
        for path in (self.binary, self.data):
            original = path.read_bytes()
            path.write_bytes(b"x" * len(original))
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(IntegrityError, "SHA-256"),
            ):
                self.checked()
            path.write_bytes(original)
        self.data.unlink()
        with self.assertRaisesRegex(IntegrityError, "data/words"):
            self.checked()

    def test_changed_permissions_are_never_repaired(self):
        for path, mode in (
            (self.binary, 0o744),
            (self.binary, 0o644),
            (self.data, 0o600),
        ):
            original = path.stat().st_mode & 0o777
            path.chmod(mode)
            with self.subTest(path=path, mode=mode), self.assertRaises(IntegrityError):
                self.checked()
            self.assertEqual(path.stat().st_mode & 0o777, mode)
            path.chmod(original)

    def test_matching_nonexecutable_mode(self):
        binary, data = self.manifest.files
        self.binary.chmod(0o644)
        self.manifest = replace(
            self.manifest, files=(replace(binary, mode=0o644), data)
        )
        with self.assertRaisesRegex(IntegrityError, "not executable"):
            self.checked()

    def test_symlink_at_each_component_even_to_same_contents(self):
        self.checked()
        for path in (
            self.root.parent,
            self.root,
            self.root / "bin",
            self.binary.parent,
            self.binary,
            self.data.parent,
            self.data,
        ):
            moved = path.rename(path.with_name(path.name + ".real"))
            path.symlink_to(moved)
            try:
                with self.subTest(path=path), self.assertRaises(IntegrityError):
                    self.checked()
            finally:
                path.unlink()
                moved.rename(path)

    def test_special_files(self):
        self.binary.unlink()
        self.binary.mkdir()
        with self.assertRaises(IntegrityError):
            self.checked()
        self.binary.rmdir()
        os.mkfifo(self.binary)
        with self.assertRaises(IntegrityError):
            self.checked()

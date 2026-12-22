"""Exercise the standalone checker without a build backend or package index."""

import base64
import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STARTER_FILES = (
    ".bazelversion",
    "BUILD.bazel",
    "MODULE.bazel",
    "README.md",
    "main.py",
    "src/main.rt",
)
INFO = "pyrattl-0.1.0.dist-info"
METADATA = f"{INFO}/METADATA"
WHEEL = f"{INFO}/WHEEL"
LICENSE = f"{INFO}/licenses/LICENSE"


class ReleaseReadinessTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "pyrattl-0.1.0-py3-none-any.whl"
        self.root = ROOT
        src = ROOT / "src"
        self.files = {
            path.relative_to(src).as_posix(): path.read_bytes()
            for path in (src / "pyrattl").rglob("*.py")
        }
        self.files["pyrattl/py.typed"] = (src / "pyrattl/py.typed").read_bytes()
        starter = ROOT / "templates/starter"
        if starter.is_dir():
            for name in STARTER_FILES:
                self.files[f"pyrattl/_template/{name}"] = (starter / name).read_bytes()
        self.files[LICENSE] = (ROOT / "LICENSE").read_bytes()
        self.files[WHEEL] = (
            b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
        )
        self.files[METADATA] = b"""Metadata-Version: 2.5
Name: pyrattl
Version: 0.1.0
Requires-Python: >=3.10
Project-URL: Repository, https://github.com/QuicqDev/pyrattle
Project-URL: Issues, https://github.com/QuicqDev/pyrattle/issues
License-Expression: MIT
License-File: LICENSE
Description-Content-Type: text/markdown

""" + (ROOT / "README.md").read_bytes()

    def build(self, *, corrupt: bool = False) -> None:
        rows: list[str] = []
        with zipfile.ZipFile(self.path, "w") as archive:
            for name, data in self.files.items():
                digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                rows.append(f"{name},sha256={digest.decode().rstrip('=')},{len(data)}")
                archive.writestr(name, data)
            record = f"{INFO}/RECORD"
            rows.append(f"{record},,")
            if corrupt:
                rows.pop(0)
            archive.writestr(record, "\n".join(rows))

    def check(self, *args: str, error: str = "") -> None:
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                self.root / "scripts/check_release_readiness.py",
                self.path,
                *args,
            ],
            check=False,
            cwd=self.path.parent,
            text=True,
            capture_output=True,
            timeout=15,
        )
        if error:
            self.assertEqual(result.returncode, 1, result)
            self.assertIn(error, result.stderr)
            self.assertEqual(result.stdout, "")
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(
                hashlib.sha256(self.path.read_bytes()).hexdigest(), result.stdout
            )

    def test_candidate_and_version_mismatch(self) -> None:
        self.build()
        self.check()
        self.check("--version", "0.0.1", error="expected pyrattl-0.0.1")

    def test_packaged_starter_matches_checkout(self) -> None:
        # Exercise the CLI layout even before the starter lands in this checkout.
        self.root = self.path.parent
        (self.root / "scripts").mkdir()
        for name in ("scripts/check_release_readiness.py", "LICENSE", "README.md"):
            shutil.copyfile(ROOT / name, self.root / name)
        for name in STARTER_FILES:
            source = self.root / "templates/starter" / name
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(name.encode())
            self.files[f"pyrattl/_template/{name}"] = source.read_bytes()
        for module in ("cli", "__main__"):
            self.files.setdefault(f"pyrattl/{module}.py", b"")
        for name, data in self.files.items():
            if name.startswith("pyrattl/") and not name.startswith(
                "pyrattl/_template/"
            ):
                source = self.root / "src" / name
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(data)
        self.build()
        self.check()
        key = "pyrattl/_template/.bazelversion"
        del self.files[key]
        self.build()
        self.check(error=key)
        self.files[key] = b"changed"
        self.build()
        self.check(error="differs from checkout")
        self.files["pyrattl/_template/extra"] = b""
        self.build()
        self.check(error="unexpected files")

    def test_metadata_policy(self) -> None:
        for field, original, replacement in [
            ("Version", b"0.1.0", b"0.0.1"),
            ("Name", b"Name: pyrattl", b"Name: other"),
            ("Requires-Python", b">=3.10", b">=3.12"),
            ("Requires-Dist", b"Name:", b"Requires-Dist: extra\nName:"),
            ("License-Expression", b"MIT", b"BSD"),
            ("Project-URL", b"Repository,", b"Homepage,"),
            ("Tag", b"py3-none-any", b"py3-none-win32"),
        ]:
            with self.subTest(field=field):
                key = WHEEL if field == "Tag" else METADATA
                previous = self.files[key]
                self.files[key] = previous.replace(original, replacement, 1)
                self.build()
                self.check(error=field)
                self.files[key] = previous

    def test_repacked_files(self) -> None:
        for name in (LICENSE, "pyrattl/__init__.py", "pyrattl/py.typed"):
            with self.subTest(name=name):
                original = self.files.pop(name)
                self.build()
                self.check(error=name)
                self.files[name] = b"changed"
                self.build()
                self.check(error="differs from checkout")
                self.files[name] = original
        self.files["../unexpected"] = b""
        self.build()
        self.check(error="unexpected files")

    def test_incomplete_record_and_invalid_archive(self) -> None:
        self.build(corrupt=True)
        self.check(error="RECORD missing")
        self.path.write_bytes(b"invalid")
        self.check(error="wheel check failed")

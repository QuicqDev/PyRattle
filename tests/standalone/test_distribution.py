"""Offline resolver checks using only synthetic app and bridge wheels."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import venv
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

PROJECT = Path(__file__).resolve().parents[2] / "standalone" / "distribution"
REQUEST = "pyrattl-standalone==0.1.0rc1"
PAIR = {"pyrattl-word-count": "0.1.0rc1", "pyrattl": "0.1.3"}


def build(project: Path, wheelhouse: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "hatchling",
            "build",
            "-t",
            "wheel",
            "-d",
            wheelhouse,
        ],
        cwd=project,
        check=True,
    )


def fixture(root: Path, wheelhouse: Path, name: str, version: str) -> None:
    project = root / f"{name}-{version}"
    module = project / name.replace("-", "_")
    module.mkdir(parents=True)
    (module / "__init__.py").write_text("# Local fixture only\n")
    dependencies = ["pyrattl==0.1.3"] if name == "pyrattl-word-count" else []
    (project / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "{version}"\nrequires-python = ">=3.10"\ndependencies = {dependencies}\n'
    )
    build(project, wheelhouse)


def wheel(wheelhouse: Path, name: str, version: str) -> Path:
    return wheelhouse / f"{name.replace('-', '_')}-{version}-py3-none-any.whl"


def install(root: Path, wheelhouse: Path) -> subprocess.CompletedProcess[str]:
    # Run pip from the test harness so even the installer is absent in the target.
    target = root / "env"
    venv.create(target, with_pip=False)
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--python",
            target,
            "install",
            "--no-index",
            "--no-cache-dir",
            "--only-binary=:all:",
            "--find-links",
            wheelhouse,
            "--report",
            "report.json",
            REQUEST,
        ],
        cwd=root,
        check=False,
        env={**os.environ, "PIP_CONFIG_FILE": os.devnull},
        capture_output=True,
        text=True,
    )


class DistributionTest(unittest.TestCase):
    def test_offline_distribution(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            house = root / "wheelhouse"
            house.mkdir()
            build(PROJECT, house)
            for name, version in PAIR.items():
                fixture(root, house, name, version)
            fixture(root, house, "pyrattl", "0.1.4")

            edition, version = REQUEST.split("==")
            with ZipFile(wheel(house, edition, version)) as archive:
                info = f"pyrattl_standalone-{version}.dist-info/"
                self.assertCountEqual(
                    archive.namelist(),
                    [info + file for file in ("METADATA", "WHEEL", "RECORD")],
                )
                metadata = BytesParser().parsebytes(archive.read(info + "METADATA"))
                self.assertCountEqual(
                    metadata.get_all("Requires-Dist", []),
                    [f"{name}=={pin}" for name, pin in PAIR.items()],
                )

            lock = {}
            for name, pin in {edition: version, **PAIR}.items():
                path = wheel(house, name, pin)
                lock[name] = (
                    pin,
                    path.as_uri(),
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                )

            for attempt in range(2):
                destination = root / str(attempt)
                result = install(destination, house)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads((destination / "report.json").read_text())
                actual = {}
                for item in report["install"]:
                    download = item["download_info"]
                    actual[item["metadata"]["name"]] = (
                        item["metadata"]["version"],
                        download["url"],
                        download["archive_info"]["hashes"]["sha256"],
                    )
                self.assertEqual(actual, lock)

            for name, pin in PAIR.items():
                with self.subTest(missing=name):
                    required = wheel(house, name, pin)
                    hidden = required.rename(root / required.name)
                    result = install(root / name, house)
                    hidden.rename(required)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"{name}=={pin}", result.stderr)

import base64
import csv
import hashlib
import io
import os
import platform
import stat
import subprocess
import sys
import zipfile
from email.parser import BytesParser
from pathlib import Path

import pytest

from standalone.build.wheel import WheelSpec, write


def _fixture(root: Path, reverse: bool = False) -> tuple[WheelSpec, Path]:
    tree = root / "stage"
    files = [
        ("demo/__init__.py", b"answer = 42\n"),
        ("demo/bin/app", b"#!/bin/sh\necho fixture\n"),
        ("demo/data,one", b"\x00\xff" * 200),
    ]
    for name, data in reversed(files) if reverse else files:
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o755 if name.endswith("/app") else 0o644)
    return WheelSpec("Demo-App", "1.0", root / "dist"), tree


def test_reproducible_wheel(tmp_path: Path):
    spec, tree = _fixture(tmp_path / "first")
    result = write(spec, tree, 1700000000)
    wheel, digest, compressed, installed = result
    other = write(*_fixture(tmp_path / "second", reverse=True), 1700000000)
    assert wheel.name == "demo_app-1.0-py3-none-linux_x86_64.whl"
    contents = wheel.read_bytes()
    assert contents == other.wheel_path.read_bytes()
    assert digest == hashlib.sha256(contents).hexdigest()
    assert compressed == len(contents)
    assert write(spec, tree, 1700000000) == result

    with zipfile.ZipFile(wheel) as archive:
        info = "demo_app-1.0.dist-info"
        metadata = BytesParser().parsebytes(archive.read(f"{info}/METADATA"))
        assert metadata["Requires-Python"] == ">=3.10"
        headers = BytesParser().parsebytes(archive.read(f"{info}/WHEEL"))
        assert headers["Root-Is-Purelib"] == "false"
        assert headers["Tag"] == "py3-none-linux_x86_64"
        assert (
            stat.S_IMODE(archive.getinfo("demo/bin/app").external_attr >> 16) == 0o755
        )
        assert all(
            m.date_time == (2023, 11, 14, 22, 13, 20) for m in archive.infolist()
        )
        assert installed == sum(len(archive.read(p)) for p in archive.namelist())
        record = f"{info}/RECORD"
        rows = list(csv.reader(io.StringIO(archive.read(record).decode())))
        assert [row[0] for row in rows] == sorted(archive.namelist())
        assert len(rows) == len(set(archive.namelist())) == 6
        for path, checksum, size in rows:
            assert not path.endswith(".pth")
            if path == record:
                assert checksum == size == ""
            else:
                data = archive.read(path)
                expected = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                assert checksum == "sha256=" + expected.decode().rstrip("=")
                assert size == str(len(data))


@pytest.mark.parametrize(
    "bad", ["z.pth", "z.dist-info/RECORD", "z.data/scripts/run", "z-link"]
)
def test_invalid_tree_discards_partial(tmp_path: Path, bad: str):
    spec, tree = _fixture(tmp_path)
    conflict = tree / bad
    conflict.parent.mkdir(parents=True, exist_ok=True)
    if bad == "z-link":
        conflict.symlink_to(tree / "demo/bin/app")
    else:
        conflict.write_text("conflict")
    with pytest.raises(ValueError, match="Unsupported wheel member"):
        write(spec, tree, 0)
    assert not list(spec.output_dir.iterdir())


def test_unreadable_subdirectory_discards_partial(tmp_path: Path, monkeypatch):
    spec, tree = _fixture(tmp_path)
    blocked = tree / "demo/bin"
    scandir = os.scandir

    def deny_scan(path):
        if not isinstance(path, int) and Path(path) == blocked:
            raise PermissionError("unreadable fixture directory")
        return scandir(path)

    monkeypatch.setattr(os, "scandir", deny_scan)
    with pytest.raises(PermissionError, match="unreadable fixture directory"):
        write(spec, tree, 0)
    assert not list(spec.output_dir.iterdir())


def test_conflict_preserves_previous_wheel(tmp_path: Path):
    spec, tree = _fixture(tmp_path)
    wheel = write(spec, tree, 0).wheel_path
    original = wheel.read_bytes()
    (tree / "demo/data,one").write_bytes(b"changed")
    with pytest.raises(FileExistsError):
        write(spec, tree, 0)
    assert list(spec.output_dir.iterdir()) == [wheel]
    assert wheel.read_bytes() == original


@pytest.mark.skipif(
    sys.platform != "linux" or platform.machine() != "x86_64",
    reason="fixture wheel targets Linux x86-64",
)
def test_pip_install(tmp_path: Path):
    wheel = write(*_fixture(tmp_path), 0).wheel_path
    env = tmp_path / "env"
    subprocess.run([sys.executable, "-I", "-m", "venv", env], check=True)
    python = env / "bin/python"
    subprocess.run(
        [
            python,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "install",
            "--no-index",
            "--no-deps",
            wheel,
        ],
        cwd=tmp_path,
        check=True,
    )
    subprocess.run(
        [
            python,
            "-I",
            "-c",
            """
import demo
from importlib.metadata import distribution
from subprocess import check_output

assert demo.answer == 42
dist = distribution("demo-app")
assert dist.version == "1.0"
assert check_output([dist.locate_file("demo/bin/app")]) == b"fixture\\n"
""",
        ],
        cwd=tmp_path,
        check=True,
    )

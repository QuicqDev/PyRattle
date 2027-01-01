"""Install the actual bridge and the synthetic app into an empty offline venv."""

import hashlib
import subprocess
import sys
import venv
from pathlib import Path
from zipfile import ZipFile

import pytest

from standalone.build.manifest import Library, PayloadFile, PayloadV1
from standalone.build.word_wheel import build
from standalone.runtime import host, linux

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def wheelhouse(tmp_path_factory):
    house = tmp_path_factory.mktemp("word-wheels")
    subprocess.run(
        [sys.executable, "-I", "-m", "hatchling", "build", "-t", "wheel", "-d", house],
        cwd=ROOT,
        check=True,
    )
    binary = b"#!/usr/bin/env python3\nimport sys\nprint(len(sys.argv[1].split()))\n"
    digest = hashlib.sha256(binary).hexdigest()
    manifest = PayloadV1(
        "fixture",
        "a" * 40,
        "word_count",
        digest,
        (Library("std.rti", digest),),
        (PayloadFile("bin/word_count", digest, 0o755),),
        "linux-x86_64",
        "skipped",
        digest,
    )
    wheel = build(manifest, binary, house, 1700000000)
    with ZipFile(wheel.wheel_path) as archive:
        assert "standalone/build/sign.py" not in archive.namelist()
        assert "standalone/build/manifest.py" in archive.namelist()
    return house


@pytest.mark.parametrize("mask", [0o022, 0o002, 0o077])
def test_install_and_run(tmp_path: Path, wheelhouse: Path, mask: int):
    env = tmp_path / "env"
    venv.create(env, with_pip=False)
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--python",
            env,
            "install",
            "--no-index",
            "--no-cache-dir",
            "--find-links",
            wheelhouse,
            "pyrattl-word-count==0.1.0rc1",
        ],
        cwd=tmp_path,
        umask=mask,
        check=True,
    )
    python = env / "bin/python"
    script = env / "bin/pyrattl-word-count"
    assert script.is_file()

    def run(*args):
        return subprocess.run(
            args, cwd=tmp_path, check=False, capture_output=True, timeout=15
        )

    assert run(python, "-I", "-c", "import pyrattl, pyrattl_word_count").returncode == 0
    routes = [(python, "-I", "-m", "pyrattl_word_count"), (script,)]
    supported, _ = host.probe(*linux.snapshot())
    for route in routes:
        for args, expected in (
            (("snow  雪 falls",), b"3\n"),
            (("",), b"0\n"),
            (("--", "--help"), b"1\n"),
        ):
            result = run(*route, *args)
            if supported:
                assert (result.returncode, result.stdout, result.stderr) == (
                    0,
                    expected,
                    b"",
                )
            else:
                assert (result.returncode, result.stdout) == (1, b"")
                assert b"failed to count words" in result.stderr
        assert run(*route).returncode == 2
    binary = next(
        env.glob("lib/python*/site-packages/pyrattl_word_count/bin/word_count")
    )
    binary.chmod(0o744)
    assert run(script, "hello").returncode == 1


def test_linux_capabilities_require_every_eligible_core():
    flags = " ".join(host.REQUIRED_FEATURES - {"osxsave", "lzcnt", "sse3"}) + " pni abm"
    cpuinfo = f"processor : 0\nflags : {flags}\n\nprocessor : 1\nflags : sse"
    aux = {"AT_PLATFORM": "x86_64"}
    assert host.probe("linux", "x86_64", aux, linux._features(cpuinfo, {0}, 6), 6)[0]
    assert not host.probe(
        "linux", "x86_64", aux, linux._features(cpuinfo, {0, 1}, 6), 6
    )[0]
    assert not host.probe("linux", "x86_64", aux, linux._features(cpuinfo, {0}, 2), 2)[
        0
    ]
    with pytest.raises(KeyError):
        linux._features(cpuinfo, {2}, 6)

"""Offline word-count wheel assembly and installed-runtime checks."""

import base64
import csv
import hashlib
import subprocess
import sys
import venv
import zipfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from standalone.build.manifest import Library, PayloadFile, PayloadV1
from standalone.build.sbom import emit
from standalone.build.word_wheel import assemble

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "pyrattl_word_count"
BINARY = b"#!/bin/sh\nprintf '3\\n'\n"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inventory(binary):
    return emit(
        {"bin/word_count": {"source": b"fixture"}},
        {"source": {"package": "wrapper", "version": "1", "supplier": "Mock"}},
        {"bin/word_count": binary},
    )


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    payload = PayloadV1(
        origin="fixture",
        revision="a" * 40,
        target="word_count",
        compiler_sha256=digest(b"compiler"),
        libraries=(Library("library/std/std.rti", digest(b"std")),),
        files=(PayloadFile("bin/word_count", digest(BINARY), 0o755),),
        platform="linux-x86_64",
        proof="requested",
        assumptions_sha256=digest(b"assumptions"),
    )
    wrapper = {
        f"{PACKAGE}/api.py": b"def count(text): return len(text.split())\n",
        f"{PACKAGE}/__init__.py": b"from .api import count\n",
        f"{PACKAGE}/__main__.py": b"def main(): return 0\n",
        "bin/word_count": BINARY,
        "standalone/runtime/linux.py": b"def snapshot(): return ()\n",
        "standalone/runtime/resource.py": b"def resolve(*args): raise RuntimeError\n",
        "standalone/runtime/host.py": b"def probe(*args): return True, ()\n",
        "standalone/build/manifest.py": b"class PayloadV1: pass\n",
    }
    notices = {
        "texts": {"SPDXRef-wrapper/license-MIT.txt": "MIT terms"},
        "blocked": [],
        "distributionBlocked": False,
        "spdx": inventory(BINARY),
    }
    return {
        "payload": payload,
        "inspection": SimpleNamespace(
            machine="x86-64", unknowns=(), sha256=digest(BINARY)
        ),
        "notices": notices,
        "wrapper_tree": wrapper,
        "bridge_pin": "pyrattl==0.1.3",
    }


def test_rejects_bundled_libraries(inputs):
    payload = inputs["payload"]
    library = PayloadFile("lib/libone.so", digest(b"one"), 0o755)
    inputs["payload"] = replace(payload, files=(*payload.files, library))
    inputs["inspection"].needed = ("libone.so",)
    inputs["inspection"].runpaths = ("$ORIGIN/../lib",)
    inputs["wrapper_tree"][library.path] = b"one"
    with pytest.raises(ValueError, match="single executable"):
        assemble(**inputs)


def test_assemble_fixture_wheel(inputs):
    inputs["inspection"].isa_notes = ("x86-64-v3",)
    result = assemble(**inputs)
    path, manifest, spdx = result
    assert manifest.origin == "fixture"
    assert spdx == inputs["notices"]["spdx"]
    assert "bin/word_count" in {item.path for item in manifest.files}
    with zipfile.ZipFile(path) as wheel:
        names = wheel.namelist()
        assert len(names) == len(set(names))
        assert wheel.read(f"{PACKAGE}/payload.json") == manifest.canonical_json()
        for item in manifest.files:
            assert digest(wheel.read(f"{PACKAGE}/{item.path}")) == item.sha256
        assert wheel.read(f"{PACKAGE}/NOTICE.txt") == b"MIT terms"
        assert (
            wheel.read(f"{PACKAGE}/notices/SPDXRef-wrapper/license-MIT.txt")
            == b"MIT terms"
        )
        info = f"{PACKAGE}-0.1.0rc1.dist-info"
        assert b"Requires-Dist: pyrattl==0.1.3\n" in wheel.read(f"{info}/METADATA")
        assert b"pyrattl_word_count.__main__:main" in wheel.read(
            f"{info}/entry_points.txt"
        )
        assert result.installed_bytes == sum(len(wheel.read(name)) for name in names)
        record = f"{info}/RECORD"
        rows = list(csv.reader(wheel.read(record).decode().splitlines()))
        assert sorted(row[0] for row in rows) == sorted(names)
        for name, checksum, size in rows:
            if name == record:
                assert checksum == size == ""
            else:
                data = wheel.read(name)
                assert size == str(len(data))
                assert checksum == "sha256=" + base64.urlsafe_b64encode(
                    hashlib.sha256(data).digest()
                ).decode().rstrip("=")
    original = path.read_bytes()
    assert assemble(**inputs).wheel.read_bytes() == original
    path.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        assemble(**inputs)
    assert path.read_bytes() == b"existing"


@pytest.mark.parametrize(
    "pin", ["pyrattl>=0.1", "pyrattl==0.1.3-foo", "pyrattl==1.*", "other==1"]
)
def test_rejects_invalid_bridge(inputs, pin):
    inputs["bridge_pin"] = pin
    with pytest.raises(ValueError, match="bridge_pin|Invalid version"):
        assemble(**inputs)


@pytest.mark.parametrize(
    "name",
    [
        "../outside.txt",
        "nested/../../outside.txt",
        "/absolute.txt",
        r"nested\outside.txt",
        "a//b",
        "a/./b",
        "C:/b",
        "",
    ],
)
def test_rejects_unsafe_notice_path(inputs, name):
    inputs["notices"]["texts"] = {"a/b": "original", name: "terms"}
    with pytest.raises(ValueError, match="unsafe notice path"):
        assemble(**inputs)


@pytest.mark.parametrize(
    "field,value",
    [
        ("isa_notes", ("x86-64-v4",)),
        ("isa_notes", ("unknown",)),
        ("unknowns", ("missing",)),
        ("unresolved", ("libmissing.so",)),
        ("runpaths", ("/tmp",)),
        ("machine", "arm"),
        ("sha256", digest(b"other")),
    ],
)
def test_unresolved_runtime(inputs, field, value):
    setattr(inputs["inspection"], field, value)
    with pytest.raises(ValueError, match="ELF"):
        assemble(**inputs)


@pytest.mark.parametrize("name", ["api.py", "__init__.py", "__main__.py"])
def test_missing_exports(inputs, name):
    inputs["wrapper_tree"][f"{PACKAGE}/{name}"] = b""
    with pytest.raises(ValueError, match="missing"):
        assemble(**inputs)


@pytest.mark.parametrize(
    "name",
    ["runtime/resource.py", "runtime/host.py", "runtime/linux.py", "build/manifest.py"],
)
def test_missing_wrapper_dependency(inputs, name):
    del inputs["wrapper_tree"][f"standalone/{name}"]
    with pytest.raises(ValueError, match="missing"):
        assemble(**inputs)


def test_colliding_sources(inputs):
    inputs["wrapper_tree"]["standalone/api.py"] = b"def count(text): return 42"
    with pytest.raises(ValueError, match="conflicting wrapper"):
        assemble(**inputs)


def test_missing_inspection_digest(inputs):
    del inputs["inspection"].sha256
    with pytest.raises(ValueError, match="ELF"):
        assemble(**inputs)


@pytest.mark.parametrize("document", [{"spdxVersion": "SPDX-2.3"}, inventory(b"other")])
def test_inventory_must_cover_executable(inputs, document):
    inputs["notices"]["spdx"] = document
    with pytest.raises(ValueError, match="SPDX"):
        assemble(**inputs)


def test_inventory_must_describe_output(inputs):
    inputs["notices"]["spdx"]["relationships"] = []
    with pytest.raises(ValueError, match="SPDX"):
        assemble(**inputs)


@pytest.mark.parametrize(
    "approval", [{}, {"distributionBlocked": 0}, {"distributionBlocked": True}]
)
def test_approval_must_be_explicit(inputs, approval):
    del inputs["notices"]["distributionBlocked"]
    del inputs["notices"]["blocked"]
    inputs["notices"].update(approval)
    with pytest.raises(ValueError, match="notice"):
        assemble(**inputs)


def test_tampered_executable(inputs):
    inputs["wrapper_tree"]["bin/word_count"] = b"changed"
    with pytest.raises(ValueError, match="SHA-256"):
        assemble(**inputs)


@pytest.mark.parametrize(
    "notices",
    [
        {},
        {"blocked": ["missing"]},
        {"texts": {"a": "text"}},
        {"spdx": {"spdxVersion": "SPDX-2.3"}},
    ],
)
def test_incomplete_notices(inputs, notices):
    inputs["notices"] = notices
    with pytest.raises(ValueError, match="notice"):
        assemble(**inputs)


def test_directory_and_content_filter(inputs, tmp_path):
    tree = tmp_path / "tree"
    for name, data in inputs["wrapper_tree"].items():
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (tree / "bin/word_count").chmod(0o755)
    for name in ("alternative.py", "compiler.py", "inject.pth", "lib.so", "std.rti"):
        (tree / PACKAGE / name).write_bytes(b"# fixture")
    inputs.update(wrapper_tree=tree, bridge_pin="pyrattl==0.1.4rc1")
    with zipfile.ZipFile(assemble(**inputs).wheel) as wheel:
        assert f"{PACKAGE}/alternative.py" in wheel.namelist()
        assert not any(
            name.endswith(("compiler.py", ".so", ".pth", ".rti"))
            for name in wheel.namelist()
        )
    (tree / "link").symlink_to(tree / PACKAGE)
    with pytest.raises(ValueError, match="link"):
        assemble(**inputs)


def test_installed_real_runtime(inputs, tmp_path):
    wrapper = {"bin/word_count": BINARY}
    for filename in ("api.py", "__main__.py", "__init__.py"):
        wrapper[f"{PACKAGE}/{filename}"] = (
            ROOT / "standalone" / PACKAGE / filename
        ).read_bytes()
    for name in (
        "runtime/resource.py",
        "runtime/host.py",
        "runtime/linux.py",
        "build/manifest.py",
    ):
        wrapper[f"standalone/{name}"] = (ROOT / "standalone" / name).read_bytes()
    inputs["wrapper_tree"] = wrapper
    wheel = assemble(**inputs).wheel
    house = tmp_path / "bridge"
    subprocess.run(
        [sys.executable, "-I", "-m", "hatchling", "build", "-t", "wheel", "-d", house],
        cwd=ROOT,
        check=True,
    )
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
            house,
            wheel,
            "pyrattl==0.1.3",
        ],
        check=True,
    )
    subprocess.run(
        [
            env / "bin/python",
            "-I",
            "-c",
            """
from pathlib import Path
import pyrattl
import pyrattl_word_count as app
from pyrattl_word_count.runtime import host, linux, resource
for module in (app, pyrattl, resource):
    assert Path(module.__file__).is_relative_to(Path(__import__('sys').prefix))
linux.snapshot = lambda: ('linux', 'x86_64', {'AT_PLATFORM': 'x86_64'}, [host.REQUIRED_FEATURES], 6)
assert app.count('one two three') == 3
Path(app.__file__).with_name('bin').joinpath('word_count').write_bytes(b'changed')
try:
    app.count('one two three')
except resource.IntegrityError as exc:
    assert 'SHA-256' in str(exc)
else:
    raise AssertionError('tampered executable accepted')
""",
        ],
        check=True,
    )

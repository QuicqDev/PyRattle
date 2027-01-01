"""Assemble the offline word-count application wheel.

The assembler is deliberately a closed operation.  It accepts an already
verified payload and inspection record, copies only the Python wrapper and the
declared executable, and writes a deterministic wheel with the bridge pinned
in its metadata.
"""

from __future__ import annotations

import ast
import base64
import csv
import hashlib
import io
import json
import shutil
import stat
import tempfile
import zipfile
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple

from packaging.version import Version

from .manifest import PayloadFile, PayloadV1
from .wheel import WheelResult, WheelSpec, write

VERSION = "0.1.0rc1"
DIST_NAME = "pyrattl-word-count"
MODULE = "pyrattl_word_count"
_TAG = "py3-none-linux_x86_64"


class WordWheelResult(NamedTuple):
    wheel: Path
    manifest: PayloadV1
    spdx: Mapping[str, Any]

    @property
    def installed_bytes(self) -> int:
        with zipfile.ZipFile(self.wheel) as archive:
            return sum(member.file_size for member in archive.infolist())

    @property
    def wheel_path(self) -> Path:
        return self.wheel


def _tree(value: Path | Mapping[str, bytes]) -> dict[str, tuple[bytes, int]]:
    """Read a wrapper tree, rejecting links and unsafe member names."""
    result: dict[str, tuple[bytes, int]] = {}
    if isinstance(value, Mapping):
        items = value.items()
        for name, data in items:
            if not isinstance(name, str) or not isinstance(data, bytes):
                raise TypeError("wrapper tree must contain relative paths and bytes")
            result[name] = (
                data,
                0o755 if Path(name).name in {"__main__.py", "word_count"} else 0o644,
            )
    else:
        if value.is_symlink() or not value.is_dir():
            raise ValueError("wrapper tree must be a directory")
        for path in value.rglob("*"):
            rel = path.relative_to(value).as_posix()
            if path.is_dir() and not path.is_symlink():
                continue
            if path.is_symlink() or not path.is_file():
                raise ValueError("wrapper tree contains a link or special file")
            result[rel] = (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
    for name in result:
        parts = name.split("/")
        if (
            "\\" in name
            or ":" in name
            or any(part in ("", ".", "..") for part in parts)
            or name.startswith("/")
        ):
            raise ValueError(f"unsafe wrapper path: {name!r}")
        if any(part.lower().endswith((".dist-info", ".data")) for part in parts):
            raise ValueError(f"metadata or cache in wrapper tree: {name}")
    return result


def _executable(payload: PayloadV1, files: dict[str, tuple[bytes, int]]) -> bytes:
    candidates = [name for name in files if Path(name).name == "word_count"]
    if len(candidates) != 1:
        raise ValueError("expected one word_count executable")
    name = candidates[0]
    data, mode = files[name]
    declared = [item for item in payload.files if Path(item.path).name == "word_count"]
    if len(declared) != 1 or not data or not mode & declared[0].mode & 0o111:
        raise ValueError("missing or non-executable word_count declaration")
    if hashlib.sha256(data).hexdigest() != declared[0].sha256:
        raise ValueError("word_count SHA-256 mismatch")
    return data


def _sources(files: dict[str, tuple[bytes, int]]) -> dict[str, tuple[bytes, int]]:
    """Select Python wrapper sources and require the bundled runtime guard."""
    sources: dict[str, tuple[bytes, int]] = {}
    for name, (data, _) in files.items():
        if not name.endswith(".py") or not (
            name.startswith((MODULE + "/", "standalone/"))
        ):
            continue
        parts = name[:-3].split("/")
        if {"compiler", "native", "__pycache__"}.intersection(parts):
            continue
        target = name.replace("standalone/", MODULE + "/", 1)
        if target in sources:
            raise ValueError(f"conflicting wrapper sources for {target}")
        sources[target] = (
            data.replace(b"from standalone.", f"from {MODULE}.".encode()),
            0o644,
        )
    required = {
        f"{MODULE}/api.py": "count",
        f"{MODULE}/__main__.py": "main",
        f"{MODULE}/__init__.py": "count",
        f"{MODULE}/runtime/resource.py": "resolve",
        f"{MODULE}/runtime/host.py": "probe",
        f"{MODULE}/runtime/linux.py": "snapshot",
        f"{MODULE}/build/manifest.py": "PayloadV1",
    }
    for name, symbol in required.items():
        data, _ = sources.get(name, (b"", 0))
        try:
            tree = ast.parse(data, filename=name)
        except SyntaxError as error:
            raise ValueError(f"invalid wrapper source: {name}") from error
        if name.endswith("/__init__.py"):
            valid = any(
                isinstance(node, ast.ImportFrom)
                and node.module == "api"
                and node.level == 1
                and any(alias.name == symbol for alias in node.names)
                for node in tree.body
            )
        else:
            valid = any(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and node.name == symbol
                for node in ast.walk(tree)
            )
        if not valid:
            raise ValueError(f"missing {symbol} in {name}")
    return sources


def _json_bytes(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


def _write_wheel(
    files: Mapping[str, tuple[bytes, int]], output: Path, bridge_pin: str
) -> WheelResult:
    stem = DIST_NAME.replace("-", "_") + "-" + VERSION
    info = stem + ".dist-info"
    metadata = (
        "Metadata-Version: 2.1\nName: pyrattl-word-count\nVersion: "
        + VERSION
        + "\nRequires-Python: >=3.10\nRequires-Dist: "
        + bridge_pin
        + "\n\n"
    ).encode()
    wheel = (
        "Wheel-Version: 1.0\nGenerator: pyrattl-word-wheel\n"
        "Root-Is-Purelib: false\nTag: " + _TAG + "\n\n"
    ).encode()
    entry = (
        b"[console_scripts]\npyrattl-word-count = pyrattl_word_count.__main__:main\n"
    )
    rows: list[tuple[str, str, str]] = []
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        partial = Path(temp) / f"{stem}-{_TAG}.whl"
        with zipfile.ZipFile(partial, "w") as archive:

            def add(name: str, data: bytes, mode: int = 0o644) -> None:
                info_obj = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info_obj.create_system = 3
                info_obj.external_attr = (stat.S_IFREG | mode) << 16
                archive.writestr(info_obj, data, compress_type=zipfile.ZIP_DEFLATED)
                digest = (
                    base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                    .decode()
                    .rstrip("=")
                )
                rows.append((name, "sha256=" + digest, str(len(data))))

            for name in sorted(files):
                add(name, files[name][0], files[name][1])
            add(f"{info}/METADATA", metadata)
            add(f"{info}/WHEEL", wheel)
            add(f"{info}/entry_points.txt", entry)
            record = f"{info}/RECORD"
            stream = io.StringIO(newline="")
            csv.writer(stream).writerows(sorted([*rows, (record, "", "")]))
            add(record, stream.getvalue().encode())
            installed = sum(member.file_size for member in archive.infolist())
        target = output / partial.name
        data = partial.read_bytes()
        try:
            target.hardlink_to(partial)
        except FileExistsError:
            if (
                target.is_symlink()
                or not target.is_file()
                or target.read_bytes() != data
            ):
                raise
    return WheelResult(target, hashlib.sha256(data).hexdigest(), len(data), installed)


def _notice_path(name: str) -> str:
    """Validate a notice path before placing it in the wheel."""
    if not name or "\\" in name or ":" in name:
        raise ValueError(f"unsafe notice path: {name!r}")
    if any(part in ("", ".", "..") for part in name.split("/")):
        raise ValueError(f"unsafe notice path: {name!r}")
    return name


def assemble(
    payload: PayloadV1,
    inspection: Any,
    notices: Mapping[str, Any],
    wrapper_tree: Path | Mapping[str, bytes],
    bridge_pin: str,
) -> WordWheelResult:
    """Build the standalone word-count wheel and return its manifest and SPDX."""
    if not isinstance(payload, PayloadV1) or payload.origin != "fixture":
        raise ValueError("word-count assembly requires a local fixture payload")
    if (
        not isinstance(bridge_pin, str)
        or not bridge_pin.startswith("pyrattl==")
        or not bridge_pin.isprintable()
    ):
        raise ValueError("bridge_pin must be an exact pyrattl==VERSION requirement")
    try:
        version = Version(bridge_pin.removeprefix("pyrattl=="))
    except Exception as error:
        raise ValueError(
            "bridge_pin must be an exact pyrattl==VERSION requirement"
        ) from error
    if str(version) != bridge_pin.removeprefix("pyrattl=="):
        raise ValueError("bridge_pin must be an exact pyrattl==VERSION requirement")
    if len(payload.files) != 1:
        raise ValueError(
            "word-count assembly supports a single executable without bundled libraries"
        )
    if any(
        note not in ("x86-64-baseline", "x86-64-v2", "x86-64-v3")
        for note in getattr(inspection, "isa_notes", ())
    ):
        raise ValueError("ELF ISA requirement is unsupported by the installed guard")
    if (
        getattr(inspection, "machine", None) not in ("x86-64", "x86_64")
        or getattr(inspection, "unknowns", None) not in ((), [])
        or getattr(inspection, "unresolved", ())
        or any(
            not path or path.startswith("/")
            for path in getattr(inspection, "runpaths", ())
        )
    ):
        raise ValueError("ELF inspection is unsupported or incomplete")
    if (
        not isinstance(notices, Mapping)
        or notices.get("distributionBlocked") is not False
        or notices.get("blocked")
    ):
        raise ValueError("notice review blocks redistribution")
    text_records = notices.get("texts")
    spdx = notices.get("spdx", notices.get("document"))
    if (
        not isinstance(text_records, Mapping)
        or not text_records
        or not isinstance(spdx, Mapping)
        or spdx.get("spdxVersion") != "SPDX-2.3"
        or spdx.get("distributionBlocked")
        or spdx.get("unknowns")
    ):
        raise ValueError("missing or blocked notices or SPDX inventory")
    files = _tree(wrapper_tree)
    executable = _executable(payload, files)
    digest = hashlib.sha256(executable).hexdigest()
    if getattr(inspection, "sha256", None) != digest:
        raise ValueError("ELF inspection SHA-256 mismatch")
    described = {
        edge.get("relatedSpdxElement")
        for edge in spdx.get("relationships", [])
        if edge.get("relationshipType") == "DESCRIBES"
        and edge.get("spdxElementId") == "SPDXRef-DOCUMENT"
    }
    checksums = [
        checksum.get("checksumValue")
        for file in spdx.get("files", [])
        if file.get("SPDXID") in described and file.get("fileName") == "bin/word_count"
        for checksum in file.get("checksums", [])
        if checksum.get("algorithm") == "SHA256"
    ]
    if checksums != [digest]:
        raise ValueError("SPDX inventory must describe bin/word_count by SHA-256")
    staged = _sources(files)
    staged[f"{MODULE}/bin/word_count"] = (executable, 0o755)
    for name, text in sorted(text_records.items()):
        if not isinstance(name, str) or not isinstance(text, str):
            raise TypeError("notice records must be text")
        if not text.strip():
            raise ValueError("empty notice text")
        safe_name = _notice_path(name)
        staged[f"{MODULE}/notices/{safe_name}"] = (text.encode(), 0o644)
    notice_text = "\n".join(text for _, text in sorted(text_records.items()))
    staged[f"{MODULE}/NOTICE.txt"] = (notice_text.encode(), 0o644)
    staged[f"{MODULE}/sbom.spdx.json"] = (_json_bytes(spdx), 0o644)

    installed = tuple(
        PayloadFile(
            name.removeprefix(MODULE + "/"), hashlib.sha256(data).hexdigest(), mode
        )
        for name, (data, mode) in sorted(staged.items())
        if name.startswith(MODULE + "/")
    )
    manifest = replace(payload, files=installed)
    staged[f"{MODULE}/payload.json"] = (manifest.canonical_json(), 0o644)
    output = Path.cwd() / "dist"
    result = _write_wheel(staged, output, bridge_pin)
    return WordWheelResult(result.wheel_path, manifest, spdx)


def build(
    manifest: PayloadV1, executable: bytes, output: Path, epoch: int
) -> WheelResult:
    """Package a single fixture executable. No producer or publication authority."""
    entry = PayloadFile("bin/word_count", hashlib.sha256(executable).hexdigest(), 0o755)
    if manifest.origin != "fixture" or manifest.files != (entry,):
        raise ValueError("expected the declared word_count fixture")
    spec = WheelSpec(
        "pyrattl-word-count",
        "0.1.0rc1",
        output,
        ("pyrattl==0.1.3",),
        ("pyrattl-word-count", "pyrattl_word_count.__main__:main"),
    )
    source = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp:
        tree = Path(temp)
        app = tree / "pyrattl_word_count"
        (app / "bin").mkdir(parents=True)
        for module in ("__init__.py", "__main__.py", "api.py"):
            shutil.copyfile(source / app.name / module, app / module)
        for module in (
            "build/manifest.py",
            "runtime/host.py",
            "runtime/resource.py",
            "runtime/linux.py",
        ):
            target = tree / "standalone" / module
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / module, target)
        (app / "payload.json").write_bytes(manifest.canonical_json())
        binary = app / entry.path
        binary.write_bytes(executable)
        binary.chmod(entry.mode)
        return write(spec, tree, epoch)

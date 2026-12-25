"""Build a Linux wheel from a staged platlib directory of fixture files."""

import base64
import csv
import hashlib
import io
import os
import re
import stat
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

_TAG = "py3-none-linux_x86_64"


@dataclass(frozen=True)
class WheelSpec:
    name: str
    version: str
    output_dir: Path
    requires: tuple[str, ...] = ()
    console_script: tuple[str, str] | None = None


class WheelResult(NamedTuple):
    wheel_path: Path
    sha256: str
    compressed_bytes: int
    installed_bytes: int


def _members(tree: Path, directory: Path | None = None):
    # Glob can suppress directory scan errors and silently omit payload files.
    with os.scandir(directory or tree) as entries:
        paths = sorted(Path(entry.path) for entry in entries)
    for path in paths:
        relative = path.relative_to(tree)
        mode = path.lstat().st_mode
        if (
            relative.parts[0].lower().endswith((".dist-info", ".data"))
            or path.name.lower().endswith(".pth")
            or "\\" in path.name
            or ":" in path.name
            or not (stat.S_ISREG(mode) or stat.S_ISDIR(mode))
        ):
            raise ValueError(f"Unsupported wheel member: {relative}")
        if stat.S_ISDIR(mode):
            yield from _members(tree, path)
        else:
            yield (
                relative.as_posix(),
                path.read_bytes(),
                0o755 if mode & 0o111 else 0o644,
            )


def write(spec: WheelSpec, tree: Path, epoch: int) -> WheelResult:
    """Publish without overwriting a conflicting wheel.

    Sizes count the complete archive and all uncompressed members respectively.
    The timestamp is UTC, subject to ZIP's 1980 minimum and two-second precision.
    """
    name = canonicalize_name(spec.name, validate=True).replace("-", "_")
    version = str(Version(spec.version))
    stem = f"{name}-{version}"
    info = f"{stem}.dist-info"
    target = spec.output_dir / f"{stem}-{_TAG}.whl"
    if (
        tree.is_symlink()
        or not tree.is_dir()
        or spec.output_dir.resolve().is_relative_to(tree.resolve())
    ):
        raise ValueError("Expected a staged directory separate from the wheel output")
    timestamp = datetime.fromtimestamp(max(epoch, 315532800), timezone.utc)
    dependencies = ""
    for dependency in spec.requires:
        if not dependency.isprintable():
            raise ValueError("invalid dependency")
        dependencies += f"Requires-Dist: {Requirement(dependency)}\n"
    metadata = (
        f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
        f"Requires-Python: >=3.10\n{dependencies}\n"
    )
    wheel = (
        "Wheel-Version: 1.0\nGenerator: pyrattl\nRoot-Is-Purelib: false\n"
        f"Tag: {_TAG}\n\n"
    )
    spec.output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=spec.output_dir) as staging:
        partial = Path(staging) / target.name
        with zipfile.ZipFile(partial, "w") as archive:
            rows: list[tuple[str, str, str]] = []

            def add(path: str, data: bytes, mode: int = 0o644) -> None:
                member = zipfile.ZipInfo(path, timestamp.timetuple()[:6])
                member.create_system = 3
                member.external_attr = (stat.S_IFREG | mode) << 16
                archive.writestr(member, data, compress_type=zipfile.ZIP_DEFLATED)
                digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                rows.append(
                    (path, "sha256=" + digest.decode().rstrip("="), str(len(data)))
                )

            for path, data, mode in _members(tree):
                add(path, data, mode)
            add(f"{info}/METADATA", metadata.encode())
            add(f"{info}/WHEEL", wheel.encode())
            if spec.console_script:
                command, function = spec.console_script
                if not re.fullmatch(
                    r"[A-Za-z0-9][A-Za-z0-9_-]*", command
                ) or not re.fullmatch(
                    r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*", function
                ):
                    raise ValueError("invalid console script")
                add(
                    f"{info}/entry_points.txt",
                    f"[console_scripts]\n{command} = {function}\n".encode(),
                )
            record = f"{info}/RECORD"
            stream = io.StringIO(newline="")
            csv.writer(stream).writerows(sorted([*rows, (record, "", "")]))
            add(record, stream.getvalue().encode())
            installed = sum(member.file_size for member in archive.infolist())

        contents = partial.read_bytes()
        try:
            target.hardlink_to(partial)
        except FileExistsError:
            if (
                target.is_symlink()
                or not target.is_file()
                or target.read_bytes() != contents
            ):
                raise
        return WheelResult(
            target, hashlib.sha256(contents).hexdigest(), len(contents), installed
        )

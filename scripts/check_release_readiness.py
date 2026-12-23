"""Compare a local pyrattl wheel with this reviewed checkout, offline."""

import argparse
import base64
import csv
import hashlib
import io
import re
import stat
import zipfile
import zlib
from email.parser import HeaderParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check_headers(raw: bytes, expected: dict[str, list[str]]) -> str:
    message = HeaderParser().parsestr(raw.decode("utf-8"))
    if message.defects:
        raise ValueError("malformed metadata headers")
    for key, values in expected.items():
        if sorted(message.get_all(key, [])) != sorted(values):
            raise ValueError(f"unexpected or missing {key}")
    body = message.get_payload()
    if not isinstance(body, str):
        raise TypeError("expected plain metadata body")
    return body


def check_record(files: dict[str, bytes], record: str) -> None:
    expected = {record: ("", "")}
    for name, data in files.items():
        if name != record:
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
            expected[name] = ("sha256=" + digest.decode().rstrip("="), str(len(data)))
    for name, digest_text, size in csv.reader(
        io.StringIO(files[record].decode()), strict=True
    ):
        if expected.pop(name, None) != (digest_text, size):
            raise ValueError(f"invalid RECORD entry for {name!r}")
    if expected:
        raise ValueError(f"RECORD missing {sorted(expected)}")


def verify(path: Path, version: str) -> str:
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:rc[0-9]+)?", version):
        raise ValueError("expected X.Y.Z or X.Y.ZrcN")
    stem = f"pyrattl-{version}"
    if path.name != f"{stem}-py3-none-any.whl":
        raise ValueError(f"expected {stem}-py3-none-any.whl")
    info = f"{stem}.dist-info"
    package = ROOT / "src" / "pyrattl"
    sources = {
        file.relative_to(package.parent).as_posix(): file
        for file in package.rglob("*.py")
    }
    sources["pyrattl/py.typed"] = package / "py.typed"
    starter = ROOT / "templates" / "starter"
    has_cli = (package / "cli.py").is_file()
    if starter.is_dir() or has_cli:
        # Hatch maps the reviewed starter into package data for python -m pyrattl.
        for name in (
            ".bazelversion",
            "BUILD.bazel",
            "MODULE.bazel",
            "README.md",
            "main.py",
            "src/main.rt",
        ):
            sources[f"pyrattl/_template/{name}"] = starter / name
    sources[f"{info}/licenses/LICENSE"] = ROOT / "LICENSE"
    metadata, wheel, record = (
        f"{info}/{key}" for key in ("METADATA", "WHEEL", "RECORD")
    )
    expected = set(sources) | {"pyrattl/__init__.py", metadata, wheel, record}
    entry_points = f"{info}/entry_points.txt"
    if has_cli:
        expected.add(entry_points)
    # Keep inspection bounded for this small pure Python distribution.
    limit = 16 * 1024 * 1024
    if path.stat().st_size > limit:
        raise ValueError("wheel exceeds 16 MiB")
    raw = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > limit:
            raise ValueError("expanded wheel exceeds 16 MiB")
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("duplicate wheel members")
        if set(names) != expected:
            raise ValueError(
                f"missing or unexpected files: {sorted(expected ^ set(names))}"
            )
        for entry in archive.infolist():
            if stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG):
                raise ValueError(f"non-regular file: {entry.filename}")
        files = {name: archive.read(name) for name in names}
    check_record(files, record)
    # Match the pinned Hatchling output exactly, including the sole script target.
    if (
        has_cli
        and files[entry_points] != b"[console_scripts]\npyrattl = pyrattl.cli:main\n"
    ):
        raise ValueError(f"unexpected contents of {entry_points}")
    for name, source in sources.items():
        if files[name] != source.read_bytes():
            raise ValueError(f"{name} differs from checkout")
    check_headers(
        files[wheel],
        {
            "Wheel-Version": ["1.0"],
            "Root-Is-Purelib": ["true"],
            "Tag": ["py3-none-any"],
        },
    )
    repo = "https://github.com/QuicqDev/PyRattle"
    description = check_headers(
        files[metadata],
        {
            "Metadata-Version": ["2.5"],
            "Name": ["pyrattl"],
            "Version": [version],
            "Requires-Python": [">=3.10"],
            "Requires-Dist": [],
            "License-Expression": ["MIT"],
            "License-File": ["LICENSE"],
            "Description-Content-Type": ["text/markdown"],
            "Project-URL": [f"Repository, {repo}", f"Issues, {repo}/issues"],
        },
    )
    if description.strip() != (ROOT / "README.md").read_text(encoding="utf-8").strip():
        raise ValueError("description differs from README.md")
    return hashlib.sha256(raw).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument(
        "--version", default="0.1.0", help="expected version (default 0.1.0)"
    )
    args = parser.parse_args()
    try:
        digest = verify(args.wheel, args.version)
    except (
        OSError,
        TypeError,
        ValueError,
        csv.Error,
        zipfile.BadZipFile,
        RuntimeError,
        zlib.error,
    ) as exc:
        parser.exit(1, f"wheel check failed: {exc}\n")
    print(f"Verified {args.wheel.name} SHA256 {digest}")


if __name__ == "__main__":
    main()

"""Verify repository pin metadata and, optionally, a Rattle checkout."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "tools/pins.json"
MANIFEST = ROOT / "tools/external-project.sha256"
HEX40 = set("0123456789abcdef")
HEX64 = HEX40


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def load_pins(path: Path = PINS) -> dict[str, Any]:
    pins = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(pins, dict) or set(pins) != {
        "upstream_sha",
        "bazel",
        "rule_hashes",
        "external_manifest",
    }:
        raise ValueError("pins.json has an unexpected schema")
    if (
        not isinstance(pins["upstream_sha"], str)
        or len(pins["upstream_sha"]) != 40
        or set(pins["upstream_sha"]) - HEX40
        or not isinstance(pins["bazel"], str)
        or not isinstance(pins["external_manifest"], str)
        or len(pins["external_manifest"]) != 64
        or set(pins["external_manifest"]) - HEX64
        or not isinstance(pins["rule_hashes"], dict)
    ):
        raise ValueError("pins.json contains invalid pin values")
    for name, value in pins["rule_hashes"].items():
        if (
            not isinstance(name, str)
            or not isinstance(value, str)
            or Path(name).is_absolute()
            or ".." in Path(name).parts
            or len(value) != 64
            or set(value) - HEX64
        ):
            raise ValueError("pins.json contains an invalid rule hash")
    return pins


def _git_head(root: Path) -> str:
    try:
        result = subprocess.check_output(
            ["git", "-C", str(root), "--no-replace-objects", "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"},
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("external project is not a usable Git checkout") from exc
    return result.strip().decode("ascii")


def _check_manifest(upstream: Path, pins: dict[str, Any]) -> None:
    source = upstream / "rattle"
    if (
        not source.is_dir()
        or source.is_symlink()
        or _git_head(upstream) != pins["upstream_sha"]
    ):
        raise ValueError("external project HEAD differs from the trusted revision")
    for line_number, line in enumerate(
        MANIFEST.read_text(encoding="ascii").splitlines(), 1
    ):
        expected, relative = line.split(maxsplit=1)
        relative = relative.strip()
        path = source / relative
        if path.is_symlink() or not path.is_file() or ".." in Path(relative).parts:
            raise ValueError(f"unsafe external manifest path at line {line_number}")
        if digest(path) != expected:
            raise ValueError(f"external manifest mismatch at line {line_number}")


def check(repo: Path = ROOT, upstream: Path | None = None) -> None:
    pins = load_pins(repo / "tools/pins.json")
    if (repo / "templates/starter/.bazelversion").read_text(
        encoding="ascii"
    ).strip() != pins["bazel"]:
        raise ValueError("Bazel pin mismatch")
    manifest = repo / "tools/external-project.sha256"
    if digest(manifest) != pins["external_manifest"]:
        raise ValueError("external manifest hash mismatch")
    entries = {}
    for line in manifest.read_text(encoding="ascii").splitlines():
        expected, name = line.split(maxsplit=1)
        entries[name.strip()] = expected
    for name, expected in pins["rule_hashes"].items():
        if entries.get(name) != expected:
            raise ValueError(f"rule hash mismatch: {name}")
    if upstream is not None:
        _check_manifest(upstream.resolve(strict=True), pins)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path)
    args = parser.parse_args()
    try:
        check(upstream=args.upstream)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    print("pin verification passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

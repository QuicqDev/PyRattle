"""Verify the reviewed Rattle checkout before using it as an external project."""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
from pathlib import Path

PINNED_REVISION = "3237c1496bb7566637d2bacf51c67d8c984d4e56"


def _revision(root: Path) -> str:
    try:
        value = subprocess.check_output(
            ["git", "-C", str(root), "--no-replace-objects", "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"},
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("external project is not a usable Git checkout") from exc
    return value.strip().decode("ascii", errors="strict")


def check(root: Path, manifest: Path) -> None:
    """Fail unless *root* is the pinned checkout and listed files match."""
    root = root.resolve(strict=True)
    source = root / "rattle"
    if not source.is_dir() or source.is_symlink():
        raise ValueError("external project must contain a rattle directory")
    if _revision(root) != PINNED_REVISION:
        raise ValueError("external project HEAD differs from the trusted revision")
    manifest = manifest.resolve(strict=True)
    for line_number, line in enumerate(manifest.read_text(encoding="ascii").splitlines(), 1):
        fields = line.split(maxsplit=1)
        if len(fields) != 2 or len(fields[0]) != 64 or any(
            character not in "0123456789abcdef" for character in fields[0]
        ):
            raise ValueError(f"invalid manifest entry at line {line_number}")
        relative = Path(fields[1])
        path = source / relative
        if (
            relative.is_absolute()
            or not relative.parts
            or ".." in relative.parts
            or not path.is_file()
            or path.is_symlink()
        ):
            raise ValueError(f"missing or unsafe manifest path at line {line_number}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != fields[0]:
            raise ValueError(f"manifest mismatch at line {line_number}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    try:
        check(args.upstream, args.manifest)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"verified {PINNED_REVISION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

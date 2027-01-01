"""Inventory the copied standard libraries for the pinned bank build."""

from __future__ import annotations

import argparse
import hashlib
import json
import stat
from pathlib import Path

# Match the ordered --library-crates and bank arguments in integration/compiler_run.py.
_NAMES = ("core", "os", "access", "heap", "global", "alloc", "std")
_SUFFIXES = (".rti", ".rtc", ".rts", ".rtg")


def _digest(root: Path, relative: Path) -> str:
    path = root / relative
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not info.st_size:
        raise ValueError(f"expected a nonempty regular file at {relative}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory(root: Path) -> dict[str, object]:
    """Read only the 28 expected files in a stable, dereferenced staging tree."""
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise ValueError("expected a copied library directory")
    libraries = []
    for name in _NAMES:
        if not stat.S_ISDIR((root / name).lstat().st_mode):
            raise ValueError(f"expected a copied directory for {name}")
        files = []
        for suffix in _SUFFIXES:
            relative = Path(name) / (name + suffix)
            files.append(
                {"path": relative.as_posix(), "sha256": _digest(root, relative)}
            )
        libraries.append({"name": name, "files": files})
    return {
        "libraries": libraries,
        "binary": {"name": "bank", "dependencies": ["core", "std"]},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("library_dir", type=Path, help="dereferenced library copy")
    parser.add_argument(
        "--check", type=Path, help="compare against a reviewed JSON inventory"
    )
    args = parser.parse_args()
    try:
        actual = inventory(args.library_dir)
        if args.check is not None:
            expected = json.loads(args.check.read_text(encoding="utf-8"))
            if expected != actual:
                raise ValueError(
                    "library inventory mismatch (graph, order, paths or digests)"
                )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(actual, indent=2))


if __name__ == "__main__":
    main()

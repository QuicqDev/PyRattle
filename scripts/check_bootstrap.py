"""Cross-check a completed pinned bootstrap's stdout and compiler without running it."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path

EQUALITY = (
    b"Stages 4 and 5 are equal. The compiler is build/rattle, and no theorem covers it."
)


def check(module: Path, record: Path) -> str:
    if (record / "bootstrap.status").read_bytes() != b"0\n":
        raise ValueError("bootstrap did not exit successfully")

    stage = 0
    previous = last = b""
    with (record / "bootstrap.out").open("rb") as output:
        for line in output:
            previous, last = last, line
            if line.startswith(b"Stage "):
                if line != f"Stage {stage}\n".encode():
                    raise ValueError("expected stages 0 through 5 in order")
                stage += 1
    if stage != 6:
        raise ValueError("expected stages 0 through 5 in order")
    if previous != EQUALITY + b"\n":
        raise ValueError("missing final stage equality message")

    compiler = module / "build/rattle"
    if (
        compiler.parent.is_symlink()
        or compiler.is_symlink()
        or not compiler.is_file()
        or compiler.stat().st_size == 0
        or not os.access(compiler, os.X_OK)
    ):
        raise ValueError("expected a regular executable at build/rattle")
    digest = hashlib.sha256()
    with compiler.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if last != f"{digest.hexdigest()}  build/rattle\n".encode():
        raise ValueError("final compiler digest mismatch")
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module", type=Path, help="upstream rattle directory")
    parser.add_argument("record", type=Path, help="private bootstrap record directory")
    args = parser.parse_args()
    try:
        print(check(args.module, args.record))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

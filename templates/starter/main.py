"""Check that a trusted program echoes its first argument on one line."""

import argparse
import sys
from pathlib import Path

from pyrattl import Program


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path, help="default: Python stand-in")
    parser.add_argument("--message", default="Hello from PyRattle")
    args = parser.parse_args()
    if args.binary is None:
        program = Program(
            sys.executable, "-I", "-X", "utf8", "-c", "import sys; print(sys.argv[1])"
        )
    else:
        program = Program(args.binary)
    result = program.run(args.message, timeout=5, stdout_limit=4096, stderr_limit=4096)
    if result.stdout != args.message + "\n":
        raise SystemExit("Unexpected echo from program")
    print(result.stdout, end="")


if __name__ == "__main__":
    main()

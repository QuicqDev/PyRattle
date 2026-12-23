"""Count words with a trusted, compiled Rattle executable."""

import argparse
import sys

from pyrattl import run_bytes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable")
    parser.add_argument("text")
    args = parser.parse_args()
    result = run_bytes(args.executable, args.text, timeout=5, stderr_limit=0)
    sys.stdout.buffer.write(result.stdout)


if __name__ == "__main__":
    main()

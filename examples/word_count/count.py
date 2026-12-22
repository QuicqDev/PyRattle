"""Count words with a trusted, compiled Rattle executable."""

import argparse

from pyrattl import run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable")
    parser.add_argument("text")
    args = parser.parse_args()
    result = run(args.executable, args.text, timeout=5)
    print(result.stdout, end="")


if __name__ == "__main__":
    main()

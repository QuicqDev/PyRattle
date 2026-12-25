"""Command-line interface for pyrattl-word-count."""

import subprocess
import sys
from collections.abc import Sequence

from standalone.runtime.resource import IntegrityError

from . import count
from .api import WordCountError


def main(argv: Sequence[str] | None = None) -> int:
    """Count a single literal argument, returning a shell exit status."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 2 and args[0] == "--":
        text = args[1]
    elif len(args) == 1 and (args[0] == "-" or not args[0].startswith("-")):
        text = args[0]
    else:
        print("usage: pyrattl-word-count [--] TEXT", file=sys.stderr)
        return 2

    try:
        result = count(text)
    except (
        IntegrityError,
        WordCountError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ):
        # Subprocess exceptions can include the entire input or partial output.
        print("pyrattl-word-count: failed to count words", file=sys.stderr)
        return 1

    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Send one JSON object to a Rattle executable and print its reply."""

import argparse
import json
from pathlib import Path

from pyrattl import run_json


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()

    request = {"message": "Hello from PyRattle", "values": [1, 2, 3]}
    reply = run_json(args.executable, request, timeout=5)
    if reply != request:
        raise SystemExit(f"Unexpected JSON reply: {reply!r}")
    print(json.dumps(reply, ensure_ascii=False))


if __name__ == "__main__":
    main()

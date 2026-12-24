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
    reply = run_json(args.executable, request, timeout=5, stderr_limit=0)
    # Python equality alone would accept true in place of 1.
    if json.dumps(reply, sort_keys=True) != json.dumps(request, sort_keys=True):
        raise SystemExit(f"Unexpected JSON reply: {reply!r}")
    print(json.dumps(reply, ensure_ascii=False))


if __name__ == "__main__":
    main()

"""One v1 byte-count exchange on binary stdin and stdout."""

import json
import sys
from typing import BinaryIO

MAX_REQUEST = 4096


def byte_count(frame: bytes) -> int | None:
    if not frame.endswith(b"\n") or b"\n" in frame[:-1] or b"\r" in frame[:-2]:
        return None
    try:
        request = json.loads(frame.decode("utf-8"))
        if not isinstance(request, list) or len(request) != 2:
            return None
        version, text = request
        if type(version) is not int or version != 1 or not isinstance(text, str):
            return None
        return len(text.encode("utf-8"))
    except (ValueError, RecursionError):
        # Includes malformed UTF-8, unpaired surrogates and excessive nesting.
        return None


def serve(reader: BinaryIO, writer: BinaryIO) -> int:
    frame = bytearray()
    while len(frame) <= MAX_REQUEST:
        chunk = reader.read(MAX_REQUEST + 1 - len(frame))
        if not chunk:
            break
        frame.extend(chunk)

    if len(frame) > MAX_REQUEST:
        response = [1, "error", "too_large"]
    elif (count := byte_count(bytes(frame))) is None:
        response = [1, "error", "invalid_request"]
    else:
        response = [1, "ok", count]
    writer.write((json.dumps(response) + "\n").encode("ascii"))
    return 0


if __name__ == "__main__":
    sys.exit(serve(sys.stdin.buffer, sys.stdout.buffer))

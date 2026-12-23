"""Replay short v1 requests against the #23 reference and optional executable."""

import argparse
import io
import json
import os
import re
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import BinaryIO, cast

Chunks = tuple[bytes, ...]
Result = tuple[bytes, int]
Fixture = Callable[[Chunks], Result]
Serve = Callable[[BinaryIO, BinaryIO], int]


def schedules(data: bytes) -> Iterator[Chunks]:
    """Every two-way split, plus bytewise reads, for small probes."""
    if len(data) > 128:
        raise ValueError("use a short probe (at most 128 bytes)")
    yield (data,) if data else ()
    if len(data) > 2:
        yield tuple(bytes([byte]) for byte in data)
    for cut in range(1, len(data)):
        yield data[:cut], data[cut:]


class Reader(io.BytesIO):
    def __init__(self, chunks: Chunks):
        super().__init__(b"".join(chunks))
        self.sizes = iter(map(len, chunks))
        self.reads: list[bytes] = []

    def read(self, size: int | None = -1, /) -> bytes:
        limit = next(self.sizes, 0)
        if size is None or size < limit:
            raise AssertionError(f"read({size}) cannot deliver scheduled {limit} bytes")
        part = super().read(limit)
        self.reads.append(part)
        return part


def python_fixture(serve: Serve) -> Fixture:
    def run(chunks: Chunks) -> Result:
        reader = Reader(chunks)
        output = io.BytesIO()
        status = serve(reader, output)
        if reader.reads != [*chunks, b""]:
            raise AssertionError(f"unexpected reads {reader.reads!r}")
        return output.getvalue(), status

    return run


def executable_fixture(command: Sequence[str], *, show_reads: bool = False) -> Fixture:
    """Linux only. Verify the child's read(0, ...) lengths including EOF."""

    def run(chunks: Chunks) -> Result:
        with tempfile.TemporaryDirectory() as directory:
            trace = Path(directory) / "reads"
            rx, tx = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            with rx, tx:
                tx.settimeout(2)
                for part in chunks:
                    if tx.send(part) != len(part):
                        raise AssertionError("partial packet")
                tx.shutdown(socket.SHUT_WR)
                process = subprocess.run(
                    ["strace", "-qq", "-e", "read", "-o", str(trace), "--", *command],
                    stdin=rx.fileno(),
                    check=False,
                    capture_output=True,
                    timeout=5,
                )
            sizes = [
                int(match[1])
                for line in trace.read_text().splitlines()
                if (match := re.fullmatch(r"read\(0, .*\)\s+= (\d+)", line))
            ]
            expected = [*map(len, chunks), 0]
            if sizes != expected:
                raise AssertionError(
                    f"unexpected stdin reads {sizes}, expected {expected} for {chunks!r}, "
                    f"exit {process.returncode}, stderr {process.stderr!r}"
                )
            if process.stderr:
                raise AssertionError(
                    f"unexpected stderr for {chunks!r}: {process.stderr!r}"
                )
            if show_reads:
                print(
                    f"stdin={b''.join(chunks)!r} reads={sizes} exit={process.returncode}"
                )
            return process.stdout, process.returncode

    return run


def decoded(result: Result) -> tuple[str, int]:
    raw, status = result
    if not raw.endswith(b"\n"):
        raise AssertionError(f"missing response LF in {raw!r}, exit {status}")
    # Preserve the distinction between booleans and integers.
    return json.dumps(json.loads(raw.decode("utf-8")), sort_keys=True), status


def check(fixture: Fixture, data: bytes, expected: Result) -> None:
    cases = schedules(data)
    baseline = decoded(fixture(next(cases)))
    if baseline != decoded(expected):
        raise AssertionError(f"{data!r} produced unexpected baseline {baseline}")
    for chunks in cases:
        actual = decoded(fixture(chunks))
        if actual != baseline:
            raise AssertionError(f"{chunks!r} produced {actual}, expected {baseline}")


def probes() -> Iterator[tuple[bytes, Result]]:
    request = '[1, "雪🙂"]'.encode()
    for ending in (b"\n", b"\r\n"):
        yield request + ending, (b'[1, "ok", 7]\n', 0)
    for prefix in (b"", request[:6], request[:-3], request[:-1], request):
        yield prefix, (b'[1, "error", "invalid_request"]\n', 0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--rattle", type=Path)
    parser.add_argument(
        "--show-reads",
        action="store_true",
        help="log verified stdin read sizes and exits",
    )
    args = parser.parse_args()
    if args.show_reads and not args.rattle:
        parser.error("--show-reads requires --rattle")
    if args.rattle:
        if not (
            args.rattle.is_absolute()
            and args.rattle.is_file()
            and os.access(args.rattle, os.X_OK)
        ):
            parser.error("--rattle requires an absolute path to an executable file")
        if sys.platform != "linux" or not shutil.which("strace"):
            parser.error("--rattle requires Linux and strace on PATH")
    serve = runpy.run_path(str(args.protocol / "reference.py"))["serve"]
    fixtures = {"Python": python_fixture(cast(Serve, serve))}
    if args.rattle:
        fixtures["Rattle"] = executable_fixture(
            [str(args.rattle)], show_reads=args.show_reads
        )
    cases: list[tuple[bytes, Result]] = []
    for row in json.loads(
        (args.protocol / "fixtures.json").read_text(encoding="utf-8")
    ):
        data = row["stdin"].encode()
        if len(data) <= 128 and json.loads(row["stdout"])[1] == "ok":
            cases.append((data, (row["stdout"].encode(), row["exit"])))
    if not cases:
        parser.error("no short successful requests in fixtures.json")
    cases.extend(probes())
    for name, fixture in fixtures.items():
        for data, expected in cases:
            check(fixture, data, expected)
        print(f"{name} passed {len(cases)} probes")
    if not args.rattle:
        print("Rattle skipped (supply --rattle)")


if __name__ == "__main__":
    main()

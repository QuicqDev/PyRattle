"""Linux-only experiment with a trusted byte echo, never a general worker."""

import os
import select
import statistics
import subprocess
import sys
import time
from collections.abc import Callable

from pyrattl import run_bytes

CAT = "/usr/bin/cat"
TIMEOUT = 5.0
REPEATS = 9
Batch = tuple[bytes, ...]


def one_shot(batch: Batch) -> None:
    for frame in batch:
        result = run_bytes(CAT, input=frame, timeout=TIMEOUT)
        if result.stdout != frame or result.stderr:
            raise ValueError("unexpected echo or diagnostics")


def exchange(writer: int, reader: int, frame: bytes, timeout: float) -> None:
    # One outstanding frame, at most Linux PIPE_BUF. Never resend a short write.
    deadline = time.monotonic() + timeout
    if not select.select([], [writer], [], timeout)[1]:
        raise TimeoutError("worker did not accept input")
    if os.write(writer, frame) != len(frame):
        raise OSError("short write")
    reply = bytearray()
    while len(reply) < len(frame):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([reader], [], [], remaining)[0]:
            raise TimeoutError("missing reply")
        chunk = os.read(reader, len(frame) - len(reply))
        if not chunk:
            raise EOFError("incomplete reply")
        reply.extend(chunk)
    if reply != frame:
        raise ValueError("incorrect echo")


def persistent(
    batch: Batch, command: tuple[str, ...] = (CAT,), timeout: float = TIMEOUT
) -> None:
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as child:
        try:
            assert child.stdin and child.stdout and child.stderr
            writer = child.stdin.fileno()
            reader = child.stdout.fileno()
            os.set_blocking(writer, False)
            for frame in batch:
                exchange(writer, reader, frame, timeout)
            child.stdin.close()
            status = child.wait(timeout=timeout)
            if status:
                raise subprocess.CalledProcessError(status, command)
            if child.stdout.read(1) or child.stderr.read(1):
                raise ValueError("unexpected trailing output or diagnostics")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=timeout)


def measure(size: int, count: int) -> None:
    batch = tuple(i.to_bytes(4, "big") + b"x" * (size - 4) for i in range(count))
    modes: tuple[Callable[[Batch], None], ...] = (one_shot, persistent)
    samples: dict[str, list[float]] = {mode.__name__: [] for mode in modes}
    for trial in range(REPEATS + 1):
        for mode in modes if trial % 2 == 0 else modes[::-1]:
            start = time.perf_counter_ns()
            mode(batch)
            elapsed = time.perf_counter_ns() - start
            if trial:
                samples[mode.__name__].append(elapsed / (count * 1e6))
    for name, values in samples.items():
        print(
            f"| {size} | {count} | {name} | {min(values):.3f} | "
            f"{statistics.median(values):.3f} | {max(values):.3f} |",
            flush=True,
        )


if __name__ == "__main__":
    if sys.platform != "linux":
        raise SystemExit("Requires Linux and trusted GNU /usr/bin/cat")
    print("| Bytes | Calls | Mode | Min ms | Median ms | Max ms |")
    print("| ---: | ---: | :--- | ---: | ---: | ---: |")
    for size in (64, 4096):
        for count in (1, 32):
            measure(size, count)

"""Measure one fresh GNU cat process per pyrattl call on Linux."""

import json
import math
import resource
import statistics
import subprocess
import sys
import time
import tracemalloc
from collections.abc import Callable

from pyrattl import run, run_bytes, run_json

CAT = "/usr/bin/cat"
SIZES = (64, 4096, 65536, 1048576)
MODES = ("text", "json", "binary")
WARMUPS = 5
SAMPLES = 100
TIMEOUT = 5


def make_case(mode: str, size: int) -> tuple[Callable[[], object], object]:
    # Match run_json's wire format, including its final newline.
    payload = {"data": "x" * (size - len('{"data": ""}\n'))}
    line = json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n"
    data = line.encode()
    if len(data) != size:
        raise ValueError("Unexpected wire size")
    if mode == "json":
        return lambda: run_json(CAT, payload, timeout=TIMEOUT), payload
    if mode == "text":
        return lambda: run(CAT, input=line, timeout=TIMEOUT).stdout, line
    if mode == "binary":
        return lambda: run_bytes(CAT, input=data, timeout=TIMEOUT).stdout, data
    raise ValueError(mode)


def measure(mode: str, size: int) -> None:
    call, expected = make_case(mode, size)
    samples = []
    for index in range(WARMUPS + SAMPLES):
        start = time.perf_counter_ns()
        result = call()
        elapsed = time.perf_counter_ns() - start
        if result != expected:
            raise RuntimeError(f"Incorrect {mode} echo at {size} bytes")
        del result
        if index >= WARMUPS:
            samples.append(elapsed / 1e6)

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Trace only an extra call so allocation tracking cannot affect latency.
    tracemalloc.start()
    result = call()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    if result != expected:
        raise RuntimeError("Incorrect echo during memory measurement")

    samples.sort()
    p95 = samples[math.ceil(0.95 * len(samples)) - 1]
    p99 = samples[math.ceil(0.99 * len(samples)) - 1]
    rate = 1000 / statistics.mean(samples)
    print(
        f"| {size} | {mode} | {statistics.median(samples):.3f} | "
        f"{p95:.3f} | {p99:.3f} | {samples[-1]:.3f} | "
        f"{rate:.1f} | {rate * size / 2**20:.3f} | {rss} | {peak / 1024:.1f} |"
    )


def main() -> None:
    if sys.platform != "linux":
        raise SystemExit("Linux required for ru_maxrss in KiB")
    if len(sys.argv) == 3 and sys.argv[1] in MODES and int(sys.argv[2]) in SIZES:
        measure(sys.argv[1], int(sys.argv[2]))
        return
    if len(sys.argv) != 1:
        raise SystemExit("Run without arguments to measure all cases")
    print(
        "| Bytes | API | p50 ms | p95 ms | p99 ms | Max ms | Calls/s | MiB/s | RSS KiB | Peak KiB |"
    )
    print("|---:|:---|---:|---:|---:|---:|---:|---:|---:|---:|", flush=True)
    # Isolate the process high-water mark for each case.
    for size in SIZES:
        for mode in MODES:
            subprocess.run(
                [sys.executable, "-I", __file__, mode, str(size)],
                check=True,
                timeout=60,
            )


if __name__ == "__main__":
    main()

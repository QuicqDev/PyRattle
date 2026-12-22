"""Compare three complete roundtrip.py reports with three reference runs."""

import argparse
import re
import statistics
from decimal import Decimal
from pathlib import Path

REFERENCE = tuple(Path(__file__).with_name(f"base{i}.md") for i in (1, 2, 3))
MAX_BYTES = 8192
HEADER = (
    "| Bytes | API | p50 ms | p95 ms | p99 ms | Max ms | Calls/s | MiB/s | RSS KiB | Peak KiB |",
    "|---:|:---|---:|---:|---:|---:|---:|---:|---:|---:|",
)
CASES = tuple(
    (str(size), mode)
    for size in (64, 4096, 65536, 1048576)
    for mode in ("text", "json", "binary")
)
# Metric index after Bytes and API, label, signed percent change at the limit.
LIMITS = (
    (0, "p50 ms", 25),
    (4, "Calls/s", -20),
    (6, "RSS KiB", 10),
    (7, "Peak KiB", 10),
)
Report = list[tuple[Decimal, ...]]


def read_report(path: Path) -> Report:
    if not path.is_file():
        raise ValueError(f"{path}: expected a regular file")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path}: report exceeds {MAX_BYTES} bytes")
    lines = data.decode("ascii").splitlines()
    if tuple(lines[:2]) != HEADER or len(lines) != len(CASES) + 2:
        raise ValueError(f"{path}: expected one complete roundtrip.py table")
    report: Report = []
    for case, line in zip(CASES, lines[2:], strict=True):
        fields = [cell.strip() for cell in line.split("|")[1:-1]]
        if (
            len(fields) != 10
            or tuple(fields[:2]) != case
            or not line.startswith("|")
            or not line.endswith("|")
        ):
            raise ValueError(f"{path}: expected row for {case}")
        for field, places in zip(fields[2:], (3, 3, 3, 3, 1, 3, 0, 1), strict=True):
            suffix = rf"\.[0-9]{{{places}}}" if places else ""
            if not re.fullmatch(r"[0-9]{1,12}" + suffix, field):
                raise ValueError(f"{path}: invalid number for {case}")
        values = tuple(map(Decimal, fields[2:]))
        if min(values) <= 0 or not values[0] <= values[1] <= values[2] <= values[3]:
            raise ValueError(f"{path}: invalid measurements for {case}")
        report.append(values)
    return report


def medians(paths: tuple[Path, ...]) -> Report:
    if len({path.resolve() for path in paths}) != 3:
        raise ValueError("provide three distinct reports per group")
    reports = [read_report(path) for path in paths]
    return [
        tuple(statistics.median(column) for column in zip(*rows, strict=True))
        for rows in zip(*reports, strict=True)
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", nargs=3, type=Path)
    parser.add_argument("--reference", nargs=3, type=Path, default=REFERENCE)
    args = parser.parse_args()
    try:
        baseline = medians(tuple(args.reference))
        candidate = medians(tuple(args.candidate))
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))

    alerts = 0
    for (size, mode), old, new in zip(CASES, baseline, candidate, strict=True):
        for index, label, limit in LIMITS:
            delta = (new[index] - old[index]) * 100
            boundary = old[index] * limit
            outside = delta < boundary if limit < 0 else delta > boundary
            if outside:
                alerts += 1
                print(
                    f"{size} {mode} {label}: {old[index]} -> {new[index]} "
                    f"({delta / old[index]:+.2f}%, limit {limit:+}%)"
                )
    print(f"{alerts} alerts across {len(CASES)} cases")
    return int(alerts > 0)


if __name__ == "__main__":
    raise SystemExit(main())

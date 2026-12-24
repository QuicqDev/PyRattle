"""Screen a build host offline. See docs/live-validation.md before running tools."""

from __future__ import annotations

import argparse
import platform
import shutil
import sys
from pathlib import Path

from pyrattl.toolchain import discover

PIN = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
GIB = 1024**3
DISK = 10_000_000_000
TOOLS = (
    "git",
    "gcc",
    "rustup",
    "rustc",
    "cargo",
    "bash",
    "env",
    "sha256sum",
    "install",
    "awk",
    "sed",
    "grep",
    "xargs",
    "basenc",
    "diff",
    "cmp",
    "find",
    "nproc",
    "od",
    "realpath",
    "sort",
    "comm",
    "tr",
    "uniq",
    "wc",
    "/bin/bash",
    "/usr/bin/time",
)


def memory_cap(proc: Path, root: Path) -> int | None:
    """Minimum visible hard limit on conventional Linux v1 or v2 mounts."""
    unified = ""
    for line in (proc / "self/cgroup").read_text().splitlines():
        hierarchy, controllers, path = line.split(":", 2)
        if "memory" in controllers.split(","):
            root /= "memory"
            filename = "memory.limit_in_bytes"
            break
        if hierarchy == "0" and not controllers:
            unified = path
    else:
        path = unified
        filename = "memory.max"

    if not path.startswith("/") or ".." in Path(path).parts:
        raise ValueError("unknown cgroup membership")
    group = root / path.lstrip("/")
    limits: list[int] = []
    while True:
        try:
            value = (group / filename).read_text().strip()
        except FileNotFoundError:
            # A real v2 hierarchy root lacks memory.max. A namespace root
            # may expose it and must still be checked.
            if (
                group != root
                or filename != "memory.max"
                or "memory" not in (root / "cgroup.controllers").read_text().split()
            ):
                raise
        else:
            if value != "max" or filename != "memory.max":
                if not value.isdecimal():
                    raise ValueError(f"invalid {filename}")
                limits.append(int(value))
        if group == root:
            return min(limits, default=None)
        group = group.parent


def screen(work: Path, proc: Path, cgroups: Path) -> list[str]:
    blockers: list[str] = []
    print(f"Target anthropics/rattle {PIN}")
    print(
        f"Host {sys.platform} {platform.machine()}, Python {platform.python_version()}"
    )
    tools = discover()
    if tools.unsupported_host:
        blockers.append(tools.unsupported_host)

    try:
        flags = [
            line.partition(":")[2].split()
            for line in (proc / "cpuinfo").read_text().splitlines()
            if line.partition(":")[0].strip() == "flags"
        ]
        print(f"CPU flag records: {len(flags)}")
        if not flags or any("avx2" not in record for record in flags):
            blockers.append("AVX2 missing or unknown")
    except (OSError, ValueError) as exc:
        blockers.append(f"AVX2 unknown: {exc}")

    try:
        total = next(
            line.split()
            for line in (proc / "meminfo").read_text().splitlines()
            if line.startswith("MemTotal:")
        )
        if len(total) != 3 or total[2] != "kB" or not total[1].isdecimal():
            raise ValueError("invalid MemTotal")
        ram = int(total[1]) * 1024
        print(f"MemTotal bytes: {ram}")
        if ram < 32 * GIB:
            blockers.append("MemTotal below 32 GiB")
    except (OSError, ValueError, StopIteration) as exc:
        blockers.append(f"MemTotal unknown: {exc}")

    try:
        cap = memory_cap(proc, cgroups)
        print(f"Visible cgroup limit bytes: {cap if cap is not None else 'max'}")
        if cap is not None and cap < 32 * GIB:
            blockers.append("cgroup memory limit below 32 GiB")
    except (OSError, ValueError) as exc:
        blockers.append(f"cgroup memory limit unknown: {exc}")

    try:
        if not work.is_dir():
            raise NotADirectoryError(work)
        free = shutil.disk_usage(work).free
        print(f"Free disk bytes at {work}: {free}")
        if free < DISK:
            blockers.append("less than 10 GB free disk")
    except OSError as exc:
        blockers.append(f"disk unknown: {exc}")

    paths = {name: shutil.which(name) for name in TOOLS}
    paths["bazel"] = str(tools.bazel.path) if tools.bazel.status == "unknown" else None
    for name, path in paths.items():
        print(f"{name}: {path or 'missing'}")
        if not path:
            blockers.append(f"{name} missing or unusable")
    return blockers


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="existing build directory")
    args = parser.parse_args()
    blockers = screen(args.work, Path("/proc"), Path("/sys/fs/cgroup"))
    for reason in blockers:
        print(f"BLOCKED: {reason}")
    print("Screen only. Available RAM, tool versions, trust and proofs are unverified.")
    return int(bool(blockers))


if __name__ == "__main__":
    sys.exit(main())

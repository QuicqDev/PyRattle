"""Read Linux x86-64 capabilities lazily, without launching helper programs."""

import ctypes
import os
import sys
from pathlib import Path

from .resource import HostSnapshot

_UNKNOWN: HostSnapshot = ("", "", None, None, None)
_AT_PLATFORM = 15
_SYS_ARCH_PRCTL = 158
_ARCH_GET_XCOMP_PERM = 0x1022


def _features(cpuinfo: str, eligible: set[int], state: int) -> list[set[str]]:
    cores = {}
    for block in cpuinfo.strip().split("\n\n"):
        fields = {
            k.strip(): v.strip()
            for line in block.splitlines()
            if ":" in line
            for k, v in [line.split(":", 1)]
        }
        cpu = int(fields["processor"])
        if cpu in cores:
            raise ValueError("duplicate logical processor")
        flags = set(fields["flags"].split())
        if "pni" in flags:
            flags.add("sse3")
        if "abm" in flags:
            flags.add("lzcnt")
        # Linux exposes AVX only with OS XSAVE support. Also require the
        # kernel to grant this process both XMM and YMM state components.
        if {"avx", "xsave"} <= flags and state & 6 == 6:
            flags.add("osxsave")
        cores[cpu] = flags
    return [cores[cpu] for cpu in sorted(eligible)]


def snapshot() -> HostSnapshot:
    """Use the kernel's AVX usability and xstate permissions, failing closed."""
    if (
        sys.platform != "linux"
        or os.uname().machine != "x86_64"
        or ctypes.sizeof(ctypes.c_void_p) != 8
    ):
        return _UNKNOWN
    try:
        libc = ctypes.CDLL(None)
        platform = libc.getauxval
        platform.argtypes = [ctypes.c_ulong]
        platform.restype = ctypes.c_char_p
        if platform(_AT_PLATFORM) != b"x86_64":
            return _UNKNOWN
        state = ctypes.c_ulong()
        if (
            libc.syscall(_SYS_ARCH_PRCTL, _ARCH_GET_XCOMP_PERM, ctypes.byref(state))
            != 0
        ):
            return _UNKNOWN
        eligible = os.sched_getaffinity(0)
        flags = _features(Path("/proc/cpuinfo").read_text(), eligible, state.value)
        if eligible != os.sched_getaffinity(0):
            return _UNKNOWN
        return ("linux", "x86_64", {"AT_PLATFORM": "x86_64"}, flags, state.value & 6)
    except (AttributeError, OSError, KeyError, ValueError):
        return _UNKNOWN

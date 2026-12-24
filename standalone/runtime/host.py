"""Preflight injected Linux x86-64 capabilities without executing host code."""

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet

# Cumulative x86-64 psABI levels, using normalized names for CPUID features.
_BASE = {"cmov", "cx8", "fpu", "fxsr", "mmx", "sse", "sse2", "syscall"}
_V2 = {"cx16", "lahf_lm", "popcnt", "sse3", "sse4_1", "sse4_2", "ssse3"}
_V3 = {
    "avx",
    "avx2",
    "bmi1",
    "bmi2",
    "f16c",
    "fma",
    "lzcnt",
    "movbe",
    "osxsave",
    "xsave",
}
REQUIRED_FEATURES = frozenset(_BASE | _V2 | _V3)


def probe(
    os: str,
    arch: str,
    auxv: Mapping[str, object] | None,
    cpu_flags: Sequence[AbstractSet[str]] | None,
    xstate: int | None,
) -> tuple[bool, list[str]]:
    """Check a synthetic snapshot covering every core eligible for execution.

    auxv contains decoded AT_PLATFORM. cpu_flags holds one normalized set per
    core (including OSXSAVE from CPUID, not raw /proc/cpuinfo). xstate is the
    common enabled XCR0 mask, not the set of states supported by hardware.
    Unknown inputs fail closed. This function never samples or launches anything.
    """
    reasons = []
    if os not in ("linux", "Linux"):
        reasons.append("requires Linux")
    if arch != "x86_64":
        reasons.append("requires x86_64")
    if not isinstance(auxv, Mapping) or auxv.get("AT_PLATFORM") != "x86_64":
        reasons.append("missing or incompatible AT_PLATFORM")

    if not isinstance(cpu_flags, Sequence) or not cpu_flags:
        reasons.append("unknown CPU flags")
    else:
        for core, flags in enumerate(cpu_flags):
            if not isinstance(flags, AbstractSet):
                reasons.append(f"core {core}: unknown CPU flags")
                continue
            missing = REQUIRED_FEATURES.difference(flags)
            if missing:
                reasons.append(f"core {core}: missing {', '.join(sorted(missing))}")

    if type(xstate) is not int or not 0 <= xstate < 1 << 64:
        reasons.append("unknown XCR0 state")
    else:
        for bit, name in ((1, "XMM"), (2, "YMM")):
            if not xstate & (1 << bit):
                reasons.append(f"OS has not enabled {name}")

    return not reasons, reasons

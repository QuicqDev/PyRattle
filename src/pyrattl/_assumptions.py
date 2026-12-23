"""Internal evidence for a single configured Rattle binary. No build discovery."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from stat import S_ISREG
from typing import Literal

# compiler/cli/rattle/src/axioms.rt at 3237c149. Logic-only lists differ.
_MIR_HEADING = (
    "this verdict is conditional: the program's MIR keeps `main`'s contract "
    "if these axioms hold\n"
)


@dataclass(frozen=True)
class Build:
    """Expected main-workspace label, invocation and configured output root."""

    target: str
    invocation: str
    bin_root: Path
    inputs_digest: str | None = None
    configuration_digest: str | None = None

    def executable(self) -> Path:
        package, sep, name = self.target.removeprefix("//").partition(":")
        parts = (package.split("/") if package else []) + name.split("/")
        if (
            not self.invocation.strip()
            or not self.bin_root.is_absolute()
            or ".." in self.bin_root.parts
            or not self.target.startswith("//")
            or not sep
            or any(
                part in ("", ".", "..") or any(c in part for c in ":\\\0")
                for part in parts
            )
        ):
            raise ValueError(
                "Expected //package:name, invocation ID and absolute bin root"
            )
        return self.bin_root.joinpath(*parts)


@dataclass(frozen=True)
class BinaryOutputs:
    """Trusted adapter input from one successful target's default outputs."""

    build: Build
    executable: Path
    sidecar: Path | None
    sidecar_sha256: str | None
    executable_sha256: str | None = None
    bazel_configuration_id: str | None = None


@dataclass(frozen=True)
class AssumptionEvidence:
    build: Build
    source: Path
    status: Literal["unbound", "stale", "missing", "unreadable", "empty", "present"]
    assumptions: str | None = None
    scope: Literal["conditional-mir", "unknown"] = "unknown"
    digest: str | None = None


def collect(build: Build, outputs: BinaryOutputs | None) -> AssumptionEvidence:
    """Read only the declared sibling with independently supplied content identity."""
    executable = build.executable()
    source = executable.with_name(executable.name + ".verdict.axioms")
    if outputs is None:
        return AssumptionEvidence(build, source, "unbound")
    if outputs.build != build or outputs.executable != executable:
        return AssumptionEvidence(build, source, "stale")
    if outputs.sidecar is None:
        return AssumptionEvidence(build, source, "missing")
    if outputs.sidecar != source:
        return AssumptionEvidence(build, source, "stale")
    if not outputs.sidecar_sha256:
        return AssumptionEvidence(build, source, "unbound")

    try:
        info = source.lstat()
        if (
            not S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or source.resolve(strict=True) != source
        ):
            return AssumptionEvidence(build, source, "unreadable")
        data = source.read_bytes()
    except FileNotFoundError:
        return AssumptionEvidence(build, source, "missing")
    except OSError:
        return AssumptionEvidence(build, source, "unreadable")

    digest = sha256(data).hexdigest()
    if digest != outputs.sidecar_sha256:
        return AssumptionEvidence(build, source, "stale")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return AssumptionEvidence(build, source, "unreadable")
    return AssumptionEvidence(
        build,
        source,
        "present" if data else "empty",
        text,
        "conditional-mir" if text.startswith(_MIR_HEADING) else "unknown",
        digest,
    )

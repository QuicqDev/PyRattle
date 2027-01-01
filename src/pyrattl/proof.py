"""Report evidence for one build without inferring a theorem from its exit code."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from stat import S_ISREG
from types import MappingProxyType
from typing import Literal

from ._actions import ActionRecord, PlannedAction
from ._assumptions import AssumptionEvidence, BinaryOutputs, Build, collect
from ._bep import _object, _records
from ._execution_index import Execution, ExecutionIndex
from .build import _default_outputs, _local_file
from .compiler_diagnostics import Diagnostic, parse_diagnostics
from .project import CommandResult, validate_target

__all__ = [
    "BinaryOutputs",
    "Build",
    "ProofCorroboration",
    "ProofProvenance",
    "ProofReport",
    "proof_report",
]

Mode = Literal["proved", "unproved"]
Verdict = Literal["verified", "failed", "skipped", "indeterminate"]
Freshness = Literal["unbound", "stale", "fresh"]


@dataclass(frozen=True)
class ProofCorroboration:
    """Independent Action v1 chain used to authorize a positive verdict.

    ``action`` and the planned graph come from a trusted build-side record.
    ``execution_index`` must be a complete independently authenticated index.
    The installed mapping binds Action v1 publication names to the files under
    review. Cache records are supplied when the action was served from cache.
    """

    action: ActionRecord
    actions: Iterable[PlannedAction]
    execution_index: ExecutionIndex
    workspace: str
    installed: Mapping[str, Path]
    cache_records: Iterable[Execution] = ()
    cache_complete: bool = False
    reviewed: bool = False

    def __post_init__(self) -> None:
        # Detach nested action data as well as the caller's iterables.
        records = tuple(
            replace(record, action=replace(record.action))
            for record in self.cache_records
        )
        object.__setattr__(self, "action", replace(self.action))
        object.__setattr__(self, "actions", tuple(self.actions))
        object.__setattr__(self, "cache_records", records)
        object.__setattr__(self, "installed", MappingProxyType(dict(self.installed)))


CorroborationSource = (
    ProofCorroboration | Callable[[str, str], ProofCorroboration | None]
)


@dataclass(frozen=True)
class ProofProvenance:
    """Expected configuration and independent lookup by target and invocation."""

    bin_root: Path
    inputs_digest: str
    configuration_digest: str
    lookup: Callable[[str, str], BinaryOutputs | None]
    upstream_revision: str | None = None
    tool_versions: tuple[tuple[str, str], ...] = ()
    actual_mode: Mode | None = None


def _validate_modes(requested: Mode, actual: Mode | None, allow_unproved: bool) -> None:
    if requested not in ("proved", "unproved") or actual not in (
        None,
        "proved",
        "unproved",
    ):
        raise ValueError("Unknown proof mode")
    if requested == "unproved" and allow_unproved is not True:
        raise ValueError("Requesting unproved builds requires allow_unproved=True")


@dataclass(frozen=True)
class ProofReport:
    """Snapshot of the command, observed outputs and independently bound evidence."""

    command: CommandResult
    target: str
    invocation: str
    outputs: tuple[Path, ...]
    requested_mode: Mode
    actual_mode: Mode | None
    allow_unproved: bool
    upstream_revision: str | None
    tool_versions: tuple[tuple[str, str], ...]
    inputs_digest: str | None
    bin_root: Path | None
    artifact_digests: tuple[tuple[Path, str], ...]
    evidence: AssumptionEvidence | None
    freshness: Freshness
    verdict: Verdict
    diagnostics: tuple[str, ...]
    events: bytes
    configuration_digest: str | None
    corroborated: bool = False
    corroboration_scope: str | None = None

    @property
    def compiler_diagnostics(self) -> tuple[Diagnostic, ...]:
        """Parse stderr while retaining unrecognized Bazel output."""
        return parse_diagnostics(self.command.stderr)

    @property
    def evidence_source(self) -> Path | None:
        return self.evidence.source if self.evidence else None

    @property
    def assumptions(self) -> str | None:
        return self.evidence.assumptions if self.evidence else None

    @property
    def scope(self) -> str:
        """Check this scope and the diagnostics before relying on a verified chain."""
        if self.evidence and self.evidence.status in ("present", "empty"):
            return self.evidence.scope
        # Reviewed publications contain the executable and optionally its sidecar.
        if self.corroborated and len(self.outputs) == 2 and self.evidence is None:
            return "unknown"
        if self.corroboration_scope is not None:
            return self.corroboration_scope
        return self.evidence.scope if self.evidence else "unknown"


def _digest(path: Path) -> str | None:
    if not path.is_absolute() or ".." in path.parts:
        return None
    try:
        info = path.lstat()
        if (
            not S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or path.resolve(strict=True) != path
        ):
            return None
        digest = sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()
    except (OSError, ValueError):
        return None


def _check_failure(events: bytes, target: str, invocation: str) -> None:
    """Require a failed configured target in this Bazel build."""
    failed = finished = False
    for kind, identity, field, data in _records(events):
        if kind == "started":
            if (
                field != "started"
                or data.get("uuid") != invocation
                or data.get("command") != "build"
            ):
                raise ValueError("Unexpected Bazel invocation")
        elif kind == "targetCompleted" and identity.get("label") == target:
            aspect = identity.get("aspect", "")
            if not isinstance(aspect, str):
                raise TypeError("Invalid target aspect")
            if aspect:
                continue
            config = _object(identity.get("configuration")).get("id")
            if (
                failed
                or finished
                or not isinstance(config, str)
                or not config.strip()
                or config == "none"
                or field != "completed"
                or data.get("success", False) is not False
            ):
                raise ValueError("Ambiguous failed target completion")
            failed = True
        elif kind == "buildFinished":
            code = _object(data.get("exitCode"))
            if (
                not failed
                or finished
                or identity
                or field != "finished"
                or data.get("overallSuccess", False) is not False
                or code.get("name") != "BUILD_FAILURE"
                or type(code.get("code")) is not int
                or code["code"] != 1
            ):
                raise ValueError("Inconsistent build failure")
            finished = True
    if not finished:
        raise ValueError("Incomplete failure events")


def _check_events(
    events: bytes,
    target: str,
    invocation: str,
    outputs: tuple[Path, ...],
    configuration_id: str | None,
) -> None:
    """Cross-check trusted BEP records, including the announced event graph."""
    if configuration_id is not None and not configuration_id.strip():
        raise ValueError("Empty Bazel configuration ID")
    files = _default_outputs(events, invocation, target)
    for kind, identity, field, data in _records(events):
        if kind == "buildFinished" and (
            identity
            or field != "finished"
            or data.get("overallSuccess", True) is not True
            or "failureDetail" in data
            or type(_object(data.get("exitCode")).get("code", 0)) is not int
        ):
            raise ValueError("Conflicting Bazel finish")
        if (
            kind == "targetCompleted"
            and identity.get("label") == target
            and not identity.get("aspect")
            and "failureDetail" in data
        ):
            raise ValueError("Conflicting target completion")
        if (
            kind == "targetCompleted"
            and identity.get("label") == target
            and not identity.get("aspect")
            and configuration_id is not None
            and _object(identity.get("configuration")).get("id") != configuration_id
        ):
            raise ValueError("Bazel configuration differs from the proof record")
    if len(files) != len(outputs) or {_local_file(f) for f in files} != set(outputs):
        raise ValueError("Bazel default outputs differ from the proof record")


def _bind(
    build: Build,
    record: BinaryOutputs,
    outputs: tuple[Path, ...],
    digests: dict[Path, str],
    executable_sha256: str,
) -> tuple[Freshness, AssumptionEvidence | None]:
    for identity in (build, record.build):
        if not (
            identity.inputs_digest
            and identity.inputs_digest.strip()
            and identity.configuration_digest
            and identity.configuration_digest.strip()
        ):
            return "unbound", None
    executable = build.executable()
    expected = {executable}
    if record.sidecar is not None:
        expected.add(executable.with_name(executable.name + ".verdict.axioms"))
    if (
        record.build != build
        or record.executable != executable
        or len(outputs) != len(expected)
        or set(outputs) != expected
        or digests.get(executable) != executable_sha256
        or (
            record.executable_sha256 is not None
            and record.executable_sha256 != executable_sha256
        )
    ):
        return "stale", None

    evidence = collect(build, record)
    if evidence.status == "stale":
        return "stale", evidence
    if evidence.digest is None:
        return "unbound", evidence
    if digests.get(evidence.source) != evidence.digest:
        return "stale", None
    return "fresh", evidence


def _corroborate(
    chain: ProofCorroboration,
    *,
    target: str,
    invocation: str,
    outputs: tuple[Path, ...],
    build: Build | None,
    inputs_digest: str | None,
    configuration_digest: str | None,
    executable_sha256: str | None,
    upstream_revision: str | None,
    binary_outputs: BinaryOutputs | None,
    freshness: Freshness,
    events: bytes,
) -> str:
    """Require every supplied observation to agree with the reviewed action."""
    action = chain.action
    index = chain.execution_index
    if (
        chain.reviewed is not True
        or type(action) is not ActionRecord
        or type(index) is not ExecutionIndex
        or action.identity[:3] != (chain.workspace, invocation, target)
        or ExecutionIndex.lookup(index, action) != "succeeded"
    ):
        raise ValueError("Missing reviewed action or successful execution")
    _check_events(events, target, invocation, outputs, action.identity[3])
    names = action.publication["outputs"]
    binary = action.publication["executable"]
    installed = chain.installed
    if (
        len(names) != len(outputs)
        or len(set(outputs)) != len(outputs)
        or len(installed) != len(names)
        or installed.keys() != set(names)
        or set(installed.values()) != set(outputs)
        or installed[binary].name != Path(binary).name
        or (
            len(names) == 2
            and installed.get(binary + ".verdict.axioms")
            != installed[binary].with_name(installed[binary].name + ".verdict.axioms")
        )
    ):
        raise ValueError("Installed outputs differ from reviewed publication")
    if (
        (inputs_digest is not None and inputs_digest != action.inputs["digest"])
        or (
            configuration_digest is not None
            and configuration_digest != action.configuration["digest"]
        )
        or (
            upstream_revision is not None
            and upstream_revision != action.producer["revision"]
        )
        or (
            executable_sha256 is not None and executable_sha256 != action.sha256[binary]
        )
        or (build is not None and build.executable() != chain.installed[binary])
    ):
        raise ValueError("Build metadata differs from reviewed action")
    if binary_outputs is not None and (
        build is None
        or binary_outputs.build != build
        or binary_outputs.executable != chain.installed[binary]
        or binary_outputs.executable_sha256 not in (None, action.sha256[binary])
        or binary_outputs.bazel_configuration_id not in (None, action.identity[3])
        or freshness == "stale"
        or (binary_outputs.sidecar is not None and freshness != "fresh")
        or (
            binary_outputs.sidecar is None
            and (len(outputs) != 1 or binary_outputs.sidecar_sha256 is not None)
        )
    ):
        raise ValueError("Independent output record conflicts with publication")
    if "cache_producer" in action.producer:
        from ._cache_record import bind_cached_binary

        bind_cached_binary(
            action,
            chain.actions,
            workspace=chain.workspace,
            invocation=invocation,
            installed=chain.installed,
            trusted_records=chain.cache_records,
            complete=chain.cache_complete,
            execution_index=index,
        )
    else:
        from ._chain import bind_checked_binary

        if chain.cache_complete is not False or tuple(chain.cache_records):
            raise ValueError("Cache evidence for an uncached action")
        bind_checked_binary(
            action,
            chain.actions,
            chain.execution_index,
            workspace=chain.workspace,
            invocation=invocation,
            installed=chain.installed,
        )
    guarantee = action.scope.get("guarantee")
    if set(action.scope) != {"guarantee"} or guarantee not in (
        "main-mir",
        "conditional-mir",
    ):
        raise ValueError("Unsupported reviewed proof scope")
    return guarantee


def proof_report(
    *,
    command: CommandResult,
    target: str,
    invocation: str,
    outputs: tuple[Path, ...] = (),
    requested_mode: Mode = "proved",
    actual_mode: Mode | None = None,
    allow_unproved: bool = False,
    upstream_revision: str | None = None,
    tool_versions: tuple[tuple[str, str], ...] = (),
    inputs_digest: str | None = None,
    configuration_digest: str | None = None,
    events: bytes = b"",
    build_diagnostics: tuple[str, ...] = (),
    bin_root: Path | None = None,
    binary_outputs: BinaryOutputs | None = None,
    executable_sha256: str | None = None,
    corroboration: ProofCorroboration | None = None,
) -> ProofReport:
    """Inspect trusted, stable default outputs. No command is launched here.

    Supply actual_mode and expected digests only from independent build metadata.
    Check scope and diagnostics even when the chain verifies.
    Freshness applies to assumption evidence, never to a proof of the executable.
    """
    validate_target(target)
    if not invocation.strip():
        raise ValueError("Expected a nonempty invocation ID")
    _validate_modes(requested_mode, actual_mode, allow_unproved)

    diagnostics = list(build_diagnostics)
    if actual_mode is None:
        diagnostics.append("Actual build mode unavailable")
    elif actual_mode != requested_mode:
        diagnostics.append("Actual build mode differs from requested mode")
    if actual_mode == "unproved" and allow_unproved is not True:
        diagnostics.append("Unproved build observed without opt-in")

    digests: dict[Path, str] = {}
    evidence = None
    freshness: Freshness = "unbound"
    verdict: Verdict
    corroborated = False
    corroboration_scope: str | None = None
    if command.returncode:
        verdict = "indeterminate"
        diagnostics.append(f"Build failed with return code {command.returncode}")
        if command.returncode == 1:
            try:
                _check_failure(events, target, invocation)
            except (TypeError, ValueError, RecursionError) as error:
                diagnostics.append(f"Proof event mismatch: {error}")
            else:
                verdict = "failed"
    elif not build_diagnostics and (
        actual_mode == "unproved"
        or (requested_mode == "unproved" and actual_mode is None)
    ):
        verdict = "skipped"
        diagnostics.append("Proofs skipped")
    else:
        verdict = "indeterminate"

    if not command.returncode:
        for path in outputs:
            digest = _digest(path)
            if digest is None:
                diagnostics.append(f"Artifact identity unavailable for {path}")
            else:
                digests[path] = digest
        if executable_sha256 is None and binary_outputs is not None:
            executable_sha256 = binary_outputs.executable_sha256
        configuration_id = (
            binary_outputs.bazel_configuration_id if binary_outputs else None
        )
        build = (
            Build(target, invocation, bin_root, inputs_digest, configuration_digest)
            if bin_root is not None
            else None
        )
        events_valid = False
        try:
            if events or configuration_id is not None:
                _check_events(events, target, invocation, outputs, configuration_id)
        except (TypeError, ValueError, OSError, RecursionError) as error:
            verdict = "indeterminate"
            diagnostics.append(f"Proof event mismatch: {error}")
        else:
            events_valid = True
            if (
                verdict != "skipped"
                and not build_diagnostics
                and build is not None
                and binary_outputs is not None
                and executable_sha256
            ):
                freshness, evidence = _bind(
                    build,
                    binary_outputs,
                    outputs,
                    digests,
                    executable_sha256,
                )
        if corroboration is not None:
            verdict = "indeterminate"
            if requested_mode != "proved" or actual_mode != "proved":
                diagnostics.append(
                    "Proof chain requires requested and actual proved modes"
                )
            elif (
                events_valid
                and not build_diagnostics
                and type(command.returncode) is int
                and len(digests) == len(outputs)
            ):
                try:
                    corroboration_scope = _corroborate(
                        corroboration,
                        target=target,
                        invocation=invocation,
                        outputs=outputs,
                        build=build,
                        inputs_digest=inputs_digest,
                        configuration_digest=configuration_digest,
                        executable_sha256=executable_sha256,
                        upstream_revision=upstream_revision,
                        binary_outputs=binary_outputs,
                        freshness=freshness,
                        events=events,
                    )
                except (
                    AttributeError,
                    KeyError,
                    TypeError,
                    ValueError,
                    OSError,
                    StopIteration,
                    RecursionError,
                ) as error:
                    diagnostics.append(f"Independent proof chain unavailable: {error}")
                else:
                    verdict = "verified"
                    corroborated = True
                    diagnostics.append("Proof chain independently corroborated")
                    if evidence is None and len(outputs) == 2:
                        diagnostics.append(
                            "Published assumptions sidecar was not inspected"
                        )
                    elif (
                        evidence
                        and evidence.scope == "conditional-mir"
                        and corroboration_scope != evidence.scope
                    ):
                        diagnostics.append(
                            "Reviewed guarantee differs from conditional MIR evidence"
                        )
        if freshness == "fresh" and evidence and evidence.scope == "unknown":
            diagnostics.append("Inspected assumptions sidecar has unknown scope")
        if verdict == "indeterminate":
            diagnostics.append("No independent proof verdict available")

        if verdict != "skipped" and freshness != "fresh":
            detail = evidence.status if evidence else freshness
            diagnostics.append(f"Assumption evidence is {detail}")

    return ProofReport(
        command=command,
        target=target,
        invocation=invocation,
        outputs=outputs,
        requested_mode=requested_mode,
        actual_mode=actual_mode,
        allow_unproved=allow_unproved,
        upstream_revision=upstream_revision,
        tool_versions=tool_versions,
        inputs_digest=inputs_digest,
        configuration_digest=configuration_digest,
        corroborated=corroborated,
        corroboration_scope=corroboration_scope,
        events=events,
        bin_root=bin_root,
        artifact_digests=tuple(digests.items()),
        evidence=evidence,
        freshness=freshness,
        verdict=verdict,
        diagnostics=tuple(diagnostics),
    )

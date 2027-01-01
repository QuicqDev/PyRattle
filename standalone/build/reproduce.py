"""Compare two isolated standalone producer runs for reproducibility.

A run is represented by a JSON evidence record in a run directory.  The record
names the input lock, executable and unsigned wheel produced by the run, and
records the private cache identity used by the isolated job.  Comparisons never
execute a producer or trust a cache.  They hash the declared artifacts and
report member-level differences for archives whose bytes differ only because
of timestamps or metadata.
"""

from __future__ import annotations

import hashlib
import json
import stat
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_EVIDENCE_NAMES = ("run.json", "evidence.json", "transcript.json", "run-evidence.json")
_LOCK_KEYS = ("input_lock", "inputs", "lock")
_EXEC_KEYS = ("executable", "executable_path", "binary")
_WHEEL_KEYS = ("unsigned_wheel", "wheel", "wheel_path")
_CACHE_KEYS = ("cache_id", "cache", "cache_key")
_RUN_KEYS = ("run_id", "id")


@dataclass
class Comparison:
    """Result of comparing two completed runs.

    ``differing_members`` contains stable labels for content differences and
    timestamp or archive metadata differences.  A false match flag always has
    at least one corresponding label.
    """

    inputs_match: bool
    executable_match: bool
    wheel_match: bool
    differing_members: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return (
            self.inputs_match
            and self.executable_match
            and self.wheel_match
            and not self.differing_members
        )

    def __iter__(self):
        yield self.inputs_match
        yield self.executable_match
        yield self.wheel_match
        yield self.differing_members


@dataclass(frozen=True)
class _Run:
    root: Path
    lock: bytes
    executable: Path
    wheel: Path
    cache_id: str
    run_id: str


def _first(record: Mapping[str, Any], keys: tuple[str, ...]) -> Any:
    values = [record[key] for key in keys if key in record]
    if len(values) > 1:
        raise ValueError(f"ambiguous evidence for {keys[0]}")
    if values:
        return values[0]
    raise ValueError(f"run evidence is missing {keys[0]}")


def _path(root: Path, value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"run evidence has invalid {label}")
    path = root / value
    if path.is_symlink():
        raise ValueError(f"linked {label}")
    path = path.resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError as error:
        raise ValueError(f"{label} escapes run root") from error
    if not path.is_file():
        raise ValueError(f"run evidence is missing {label}")
    return path


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("ambiguous JSON evidence")
    return record


def _lock_bytes(root: Path, value: Any) -> bytes:
    if isinstance(value, str):
        value = json.loads(
            _path(root, value, "input lock").read_bytes(), object_pairs_hook=_unique
        )
    if not isinstance(value, (dict, list)) or not value:
        raise ValueError("run evidence has invalid input lock")
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _record_from_path(root: Path) -> Mapping[str, Any]:
    for name in _EVIDENCE_NAMES:
        candidate = root / name
        if candidate.is_file() and not candidate.is_symlink():
            try:
                record = json.loads(
                    candidate.read_text(encoding="utf-8"), object_pairs_hook=_unique
                )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ValueError("run evidence is not valid JSON") from error
            if not isinstance(record, dict):
                raise ValueError("run evidence must be a JSON object")
            return record
    raise ValueError("missing run evidence")


def _load(job: Any) -> _Run:
    root_value = (
        job.get("root", job.get("run_root")) if isinstance(job, Mapping) else job
    )
    if not isinstance(root_value, (str, Path)) or not str(root_value).strip():
        raise ValueError("job must provide a run root")
    root = Path(root_value)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("run root is missing or linked")
    root = root.resolve()
    record = job if isinstance(job, Mapping) else _record_from_path(root)
    completion = [record[k] for k in ("complete", "completed") if k in record]
    if not completion or any(flag is not True for flag in completion):
        raise ValueError("run evidence is incomplete")

    lock = _lock_bytes(root, _first(record, _LOCK_KEYS))
    executable = _path(root, _first(record, _EXEC_KEYS), "executable")
    wheel = _path(root, _first(record, _WHEEL_KEYS), "unsigned wheel")
    cache = _first(record, _CACHE_KEYS)
    run_id = _first(record, _RUN_KEYS)
    if not isinstance(cache, str) or not cache.strip():
        raise ValueError("run evidence has invalid cache identity")
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("run evidence has invalid run identity")
    return _Run(root, lock, executable, wheel, cache.strip(), run_id.strip())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _wheel_differences(first: Path, second: Path) -> list[str]:
    """Return member labels, distinguishing content from ZIP timestamps."""
    try:
        with zipfile.ZipFile(first) as left, zipfile.ZipFile(second) as right:
            left_info = {i.filename: i for i in left.infolist() if not i.is_dir()}
            right_info = {i.filename: i for i in right.infolist() if not i.is_dir()}
            differences: list[str] = []
            for name in sorted(set(left_info) | set(right_info)):
                if name not in left_info or name not in right_info:
                    differences.append(f"wheel:{name}")
                    continue
                a, b = left_info[name], right_info[name]
                if left.read(a) != right.read(b):
                    differences.append(f"wheel:{name}")
                elif a.date_time != b.date_time:
                    differences.append(f"wheel:{name}:timestamp")
                elif (
                    a.external_attr != b.external_attr
                    or a.compress_type != b.compress_type
                ):
                    differences.append(f"wheel:{name}:metadata")
            return differences
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError("unsigned wheel is not a valid ZIP archive") from error


def compare(job_a: Any, job_b: Any) -> Comparison:
    """Compare two completed isolated runs and return reproducibility status.

    Reusing a private cache or a run identity is rejected before artifacts are
    compared. Missing or incomplete evidence is also rejected so a clean result
    can never be inferred from an absent producer observation.
    """
    first, second = _load(job_a), _load(job_b)
    result, _, _ = _compare(first, second)
    return result


def _compare(first: _Run, second: _Run) -> tuple[Comparison, str, str]:
    if first.root.is_relative_to(second.root) or second.root.is_relative_to(first.root):
        raise ValueError("runs must have independent roots")
    if first.cache_id == second.cache_id:
        raise ValueError("runs reuse the same cache identity")
    if first.run_id == second.run_id:
        raise ValueError("runs reuse the same run identity")

    differing: list[str] = []
    inputs_match = first.lock == second.lock
    if not inputs_match:
        differing.append("inputs:lock")

    executable_digest = _sha256(first.executable)
    executable_match = executable_digest == _sha256(second.executable)
    if not executable_match:
        differing.append("executable")

    wheel_digest = _sha256(first.wheel)
    wheel_hash_match = wheel_digest == _sha256(second.wheel)
    wheel_differences = _wheel_differences(first.wheel, second.wheel)
    if wheel_differences:
        differing.extend(wheel_differences)
    elif not wheel_hash_match:
        differing.append("wheel:archive-metadata")
    return (
        Comparison(inputs_match, executable_match, wheel_hash_match, differing),
        wheel_digest,
        executable_digest,
    )


def sign_rebuilds(
    job_a: Any, job_b: Any, statement: dict[str, Any], key_provider: Callable[[], Any]
) -> dict[str, Any]:
    """Sign only matching runs, binding wheel and canonical recipe evidence."""
    from .sign import _validate, sign

    first, second = _load(job_a), _load(job_b)
    result, wheel_digest, executable_digest = _compare(first, second)
    if not result:
        raise ValueError("rebuild mismatch prevents signing")
    snapshot = json.loads(json.dumps(statement, allow_nan=False))
    _validate(snapshot)
    subjects = {s["name"]: s["digest"]["sha256"] for s in snapshot["subject"]}
    if (
        subjects["wheel"] != wheel_digest
        or subjects["payload"] != executable_digest
        or subjects["recipe"] != hashlib.sha256(first.lock).hexdigest()
    ):
        raise ValueError(
            "statement does not describe compared wheel, payload and recipe"
        )
    with zipfile.ZipFile(first.wheel) as archive:
        members = [
            entry
            for entry in archive.infolist()
            if Path(entry.filename).name == first.executable.name
        ]
        if len(members) != 1:
            raise ValueError("expected one wheel member for the executable")
        member = members[0]
        mode = member.external_attr >> 16
        if (
            not stat.S_ISREG(mode)
            or not mode & 0o111
            or hashlib.sha256(archive.read(member)).hexdigest() != executable_digest
        ):
            raise ValueError("wheel executable does not match payload")
    return sign(snapshot, key_provider)

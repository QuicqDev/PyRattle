"""Build one trusted Rattle binary and inspect Bazel's JSON event stream."""

from __future__ import annotations

import hashlib
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from . import Program
from ._bep import _Object, _object, decode_event
from .compiler_diagnostics import Diagnostic, parse_diagnostics
from .project import CommandResult, Project, validate_target

__all__ = ["BuildResult", "build"]


@dataclass(frozen=True)
class BuildResult:
    """A completed Bazel command and its evidence, even on build failure."""

    command: CommandResult
    target: str
    executable: Path | None
    program: Program | None
    invocation: str
    outputs: tuple[Path, ...]
    events: bytes
    diagnostics: tuple[str, ...]

    @property
    def compiler_diagnostics(self) -> tuple[Diagnostic, ...]:
        """Parse stderr while retaining unrecognized Bazel output."""
        return parse_diagnostics(self.command.stderr)


def _items(record: _Object, key: str) -> list[_Object]:
    values = record.get(key, [])
    if not isinstance(values, list):
        raise TypeError(f"Invalid {key} list")
    return [_object(item) for item in values]


def _identifier(record: _Object) -> str:
    value = record.get("id")
    if not isinstance(value, str) or not value:
        raise ValueError("Missing Bazel identifier")
    return value


def _files(group: _Object, sets: dict[str, _Object]) -> list[_Object]:
    files = _items(group, "inlineFiles")
    visited: set[str] = set()
    active: set[str] = set()

    def visit(key: str) -> None:
        if key in visited:
            return
        if key in active or key not in sets:
            raise ValueError("Cyclic or missing Bazel file set")
        active.add(key)
        record = sets[key]
        files.extend(_items(record, "files"))
        for child in _items(record, "fileSets"):
            visit(_identifier(child))
        active.remove(key)
        visited.add(key)

    for ref in _items(group, "fileSets"):
        visit(_identifier(ref))
    return files


def _default_outputs(events: bytes, invocation: str, target: str) -> list[_Object]:
    sets: dict[str, _Object] = {}
    completed: _Object | None = None
    started = finished = last = False
    for line in events.splitlines():
        if last:
            raise ValueError("Events after final Bazel message")
        event = decode_event(line.decode("utf-8"))
        identity = _object(event.get("id"))
        if len(identity) != 1 or (not started and "started" not in identity):
            raise ValueError("Invalid Bazel event identity or missing build start")
        last = event.get("lastMessage") is True
        if "started" in identity:
            start = _object(event.get("started"))
            if (
                started
                or start.get("uuid") != invocation
                or start.get("command") != "build"
            ):
                raise ValueError("Unexpected Bazel invocation")
            started = True
        elif "buildFinished" in identity:
            result = _object(event.get("finished"))
            status = _object(result.get("exitCode"))
            # Protobuf JSON may omit the default numeric code (zero).
            if (
                finished
                or status.get("name") != "SUCCESS"
                or status.get("code", 0) != 0
            ):
                raise ValueError("Unsuccessful or duplicate Bazel finish")
            finished = True
        elif "namedSet" in identity:
            key = _identifier(_object(identity["namedSet"]))
            if key in sets:
                raise ValueError("Duplicate Bazel file set")
            sets[key] = _object(event.get("namedSetOfFiles"))
        elif "targetCompleted" in identity:
            label = _object(identity["targetCompleted"])
            if label.get("label") != target or label.get("aspect", "") != "":
                continue
            if finished or completed is not None:
                raise ValueError("Ambiguous target completion")
            if _identifier(_object(label.get("configuration"))) == "none":
                raise ValueError("Expected a configured target")
            completed = _object(event.get("completed"))

    if not (started and finished and last):
        raise ValueError("Incomplete Bazel event stream")
    if completed is None or completed.get("success") is not True:
        raise ValueError("Missing or unsuccessful target completion")
    groups = [g for g in _items(completed, "outputGroup") if g.get("name") == "default"]
    if len(groups) != 1 or groups[0].get("incomplete", False) is not False:
        raise ValueError("Expected one complete default output group")
    return _files(groups[0], sets)


def _local_file(record: _Object) -> Path:
    uri = record.get("uri")
    if not isinstance(uri, str) or not uri.startswith("file:///"):
        raise ValueError("Expected a local Bazel output URI")
    if re.search(r"%(?![0-9a-fA-F]{2})|[\x00-\x20]", uri):
        raise ValueError("Malformed Bazel output URI")
    parsed = urlsplit(uri)
    path = Path(unquote(parsed.path, errors="strict"))
    if parsed.query or parsed.fragment or not path.is_absolute() or ".." in path.parts:
        raise ValueError("Invalid Bazel output URI")
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or path.resolve(strict=True) != path
    ):
        raise ValueError(f"Expected an unaliased regular output: {path}")
    if "length" in record and str(info.st_size) != str(record["length"]):
        raise ValueError(f"Output length mismatch: {path}")
    if "digest" in record:
        digest = record["digest"]
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Expected a SHA-256 output digest")
        checksum = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                checksum.update(chunk)
        if checksum.hexdigest() != digest:
            raise ValueError(f"Output digest mismatch: {path}")
    return path


def _published(outputs: tuple[Path, ...], target: str) -> Path:
    # The pinned rattle_binary publishes the label name, plus an optional
    # axioms list. BEP File lacks DefaultInfo.files_to_run.executable.
    package, name = target[2:].split(":")
    candidates = [path for path in outputs if path.name == name]
    if len(candidates) != 1:
        raise ValueError("Expected one target-named output")
    binary = candidates[0]
    relative = Path(package) / name
    base = binary
    for _ in relative.parts:
        base = base.parent
    if (
        base.name != "bin"
        or base.parent.parent.name != "bazel-out"
        or base / relative != binary
        or not binary.stat().st_size
        or not os.access(binary, os.X_OK)
    ):
        raise ValueError("Expected an executable in the configured Bazel output tree")
    # Bazel may give all outputs mode 0555, including the assumptions list.
    sidecar = binary.with_name(name + ".verdict.axioms")
    if len(set(outputs)) != len(outputs) or any(
        path not in (binary, sidecar) for path in outputs
    ):
        raise ValueError("Ambiguous default outputs")
    return binary


def build(project: Project, target: str) -> BuildResult:
    """Request a normal build. Only expose a Program for a supported output."""
    target = validate_target(target)
    invocation = str(uuid4())
    events = b""
    outputs: tuple[Path, ...] = ()
    executable = None
    diagnostics: tuple[str, ...] = ()
    with TemporaryDirectory(prefix="pyrattl-build-") as directory:
        path = Path(directory).absolute() / "events.json"
        command = project.invoke(
            "bazel",
            "build",
            f"--invocation_id={invocation}",
            f"--build_event_json_file={path}",
            target,
        )
        try:
            try:
                if not stat.S_ISREG(path.lstat().st_mode):
                    raise ValueError("Invalid Bazel event file")
                events = path.read_bytes()
            except FileNotFoundError:
                pass
            hint = " See command.stderr." if command.stderr else ""
            if not events:
                raise ValueError(
                    f"Bazel exited with status {command.returncode} without writing build events.{hint}"
                )
            if command.returncode:
                raise ValueError(
                    f"Bazel exited with status {command.returncode}.{hint}"
                )
            records = _default_outputs(events, invocation, target)
            outputs = tuple(_local_file(record) for record in records)
            executable = _published(outputs, target)
        except (TypeError, ValueError, OSError, RecursionError) as error:
            diagnostics = (str(error),)
    program = Program(executable) if executable is not None else None
    return BuildResult(
        command, target, executable, program, invocation, outputs, events, diagnostics
    )

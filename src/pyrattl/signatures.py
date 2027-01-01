"""Validate unary JSON signatures without importing or executing named codecs."""

from __future__ import annotations

import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

_MAX_BYTES = 1 << 20
_MemberPath = tuple[str | int, ...]


def _member_path(parts: _MemberPath) -> str:
    return "".join(
        f"[{part}]"
        if isinstance(part, int)
        else f".{part}"
        if part.isidentifier()
        else f"[{part!r}]"
        for part in parts
    )


_VALUE_TYPES = {"str", "int", "bool", "float", "json", "null"}


@dataclass(frozen=True)
class SourceLocation:
    """Member path and, for JSON source, one-based line and column."""

    path: str
    line: int | None = None
    column: int | None = None


class SignatureSchemaError(ValueError):
    """A rejected signature with the location of the offending member."""

    def __init__(self, message: str, location: SourceLocation) -> None:
        self.location = location
        self.message = message
        where = location.path
        if location.line is not None:
            where += f" ({location.line}:{location.column})"
        super().__init__(f"{where}: {message}")


@dataclass(frozen=True)
class Manifest:
    """A validated, versioned collection of declarative signatures."""

    version: int
    signatures: tuple[dict[str, Any], ...]


def _source_offset(source: str, path: _MemberPath) -> int:
    """Follow a validation path through syntactically valid JSON.

    Skip siblings with the standard decoder. For missing members point to
    the closing delimiter of their parent.
    """
    decode = json.JSONDecoder().raw_decode
    space = re.compile(r"[ \t\r\n]*")

    def skip(pos: int) -> int:
        match = space.match(source, pos)
        assert match is not None
        return match.end()

    pos = skip(0)
    for key in path:
        if source[pos] not in "[{":
            break
        is_object = source[pos] == "{"
        pos = skip(pos + 1)
        count = 0
        while source[pos] not in "]}":
            if is_object:
                name, end = decode(source, pos)
                pos = skip(skip(end) + 1)
                if name == key:
                    break
            elif count == key:
                break
            _, end = decode(source, pos)
            pos = skip(end)
            if source[pos] == ",":
                pos = skip(pos + 1)
            count += 1
        else:
            break
    return pos


class _MemberError(SignatureSchemaError):
    def __init__(self, message: str, parts: _MemberPath) -> None:
        self.parts = parts
        super().__init__(message, SourceLocation("signature" + _member_path(parts)))


def _fail(message: str, path: _MemberPath) -> NoReturn:
    raise _MemberError(message, path)


def _object(
    value: object, path: _MemberPath, fields: set[str], *, strict: bool = True
) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail("expected an object", path)
    if strict:
        for field in value:
            if field not in fields:
                kind = "codec " if path[-1:] == ("codec",) else ""
                _fail(f"unknown {kind}field {field!r}", (*path, str(field)))
    return value


def _text(value: object, path: _MemberPath) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail("expected a non-empty string", path)
    return value


def _validate(schema: object, *, strict: bool = True) -> dict[str, Any]:
    root = _object(
        schema,
        (),
        {"name", "argument", "result", "protocol", "errors"},
        strict=strict,
    )
    _text(root.get("name"), ("name",))
    if root.get("protocol") != "json":
        _fail("expected json protocol", ("protocol",))
    names: set[str] = set()

    def register(value: object, path: _MemberPath) -> None:
        name = _text(value, path)
        if name in names:
            _fail(f"duplicate name {name!r}", path)
        names.add(name)

    for role in ("argument", "result"):
        path = (role,)
        item = _object(root.get(role), path, {"name", "type", "codec"}, strict=strict)
        if role == "argument" or "name" in item:
            register(item.get("name"), (*path, "name"))
        type_name = _text(item.get("type"), (*path, "type"))
        if type_name not in _VALUE_TYPES:
            _fail(f"unsupported type {type_name!r}", (*path, "type"))
        codec = item.get("codec")
        if isinstance(codec, dict):
            _object(codec, (*path, "codec"), {"name"}, strict=strict)
            _text(codec.get("name"), (*path, "codec", "name"))
        else:
            _text(codec, (*path, "codec"))

    errors = root.get("errors")
    if not isinstance(errors, list):
        _fail("expected an array", ("errors",))
    for index, error in enumerate(errors):
        path = ("errors", index)
        item = _object(error, path, {"name", "code", "message"}, strict=strict)
        register(item.get("name"), (*path, "name"))
        for field in ("code", "message"):
            if field in item:
                _text(item[field], (*path, str(field)))
    return root


def validate_signature_schema(schema: object, *, strict: bool = True) -> dict[str, Any]:
    """Check a decoded object or JSON text and return the validated object.

    Declare a name, one named argument, a result, protocol "json" and an
    errors array of named objects. Each endpoint requires a type (str, int,
    bool, float, null or json) and a wire codec string or {"name": string}.
    """
    if not isinstance(schema, str):
        return _validate(schema, strict=strict)
    try:
        value = _decode(schema)
    except json.JSONDecodeError as exc:
        raise SignatureSchemaError(
            exc.msg, SourceLocation("signature", exc.lineno, exc.colno)
        ) from exc
    except (ValueError, RecursionError) as exc:
        raise SignatureSchemaError(str(exc), SourceLocation("signature")) from exc
    try:
        return _validate(value, strict=strict)
    except _MemberError as exc:
        path = exc.location.path
        offset = _source_offset(schema, exc.parts)
        location = SourceLocation(
            path,
            schema.count("\n", 0, offset) + 1,
            offset - schema.rfind("\n", 0, offset),
        )
        raise SignatureSchemaError(exc.message, location) from exc


class ManifestError(ValueError):
    """A manifest could not be decoded or failed its versioned schema."""

    def __init__(self, path: Path, message: str, *, member: str = "manifest") -> None:
        self.path = path
        self.member = member
        self.message = message
        super().__init__(f"{path}: {member}: {message}")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate object member {key!r}")
        result[key] = value
    return result


def _reject_constant(token: str) -> NoReturn:
    raise ValueError(f"invalid JSON constant {token}")


def _decode(source: str) -> Any:
    return json.loads(
        source,
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_constant,
    )


def _open_nonblocking(path: str, flags: int) -> int:
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0))


def load_manifest(
    path: Path,
    *,
    strict: bool = True,
    strict_unknown_fields: bool | None = None,
) -> Manifest:
    """Read and validate a JSON signature manifest without importing code.

    Version 1 manifests contain an object with an integer ``version`` and a
    non-empty ``signatures`` array. Every array member is validated by the
    declarative signature schema. ``strict=False`` permits forward-compatible
    unknown JSON members while retaining all known data.
    """
    if strict_unknown_fields is not None:
        strict = strict_unknown_fields
    path = Path(path)
    try:
        with open(path, "rb", opener=_open_nonblocking) as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ManifestError(path, "expected a regular file")
            data = stream.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            raise ManifestError(path, "manifest exceeds 1 MiB")
        source = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ManifestError(path, "expected UTF-8 JSON") from exc
    except OSError as exc:
        raise ManifestError(path, "cannot read file") from exc
    try:
        value = _decode(source)
    except json.JSONDecodeError as exc:
        raise ManifestError(
            path, f"invalid JSON at {exc.lineno}:{exc.colno}: {exc.msg}"
        ) from exc
    except (ValueError, RecursionError) as exc:
        raise ManifestError(path, str(exc)) from exc
    if not isinstance(value, dict):
        raise ManifestError(path, "expected an object")
    allowed = {"version", "signatures"}
    if strict:
        for key in value:
            if key not in allowed:
                raise ManifestError(
                    path,
                    f"unknown field {key!r}",
                    member="manifest" + _member_path((key,)),
                )
    version = value.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ManifestError(path, "expected integer version", member="manifest.version")
    if version != 1:
        raise ManifestError(
            path, f"unsupported version {version!r}", member="manifest.version"
        )
    signatures = value.get("signatures")
    if not isinstance(signatures, list) or not signatures:
        raise ManifestError(
            path, "expected a non-empty array", member="manifest.signatures"
        )
    validated: list[dict[str, Any]] = []
    names: set[str] = set()
    for index, signature in enumerate(signatures):
        member = f"manifest.signatures[{index}]"
        try:
            validated_signature = _validate(signature, strict=strict)
        except _MemberError as exc:
            detail = _member_path(exc.parts)
            raise ManifestError(path, exc.message, member=member + detail) from exc
        name = validated_signature["name"]
        if name in names:
            raise ManifestError(
                path,
                f"duplicate signature name {name!r}",
                member=f"{member}.name",
            )
        names.add(name)
        validated.append(validated_signature)
    return Manifest(version, tuple(validated))

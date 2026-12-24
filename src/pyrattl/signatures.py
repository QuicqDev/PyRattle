"""Side-effect-free validation for declarative unary call signatures."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

_SCALAR_TYPES = {"str", "int", "bool", "float"}
_VALUE_TYPES = _SCALAR_TYPES | {"json", "null"}
_PROTOCOLS = {"json"}
_TOP_LEVEL = {"name", "argument", "result", "protocol", "errors"}
_ENDPOINT_FIELDS = {"name", "type", "codec"}


@dataclass(frozen=True)
class SourceLocation:
    """Location associated with a rejected schema path."""

    path: str
    line: int = 1
    column: int = 1


class SignatureSchemaError(ValueError):
    """A schema rejection with a stable path and source location."""

    def __init__(self, message: str, *, path: str, line: int = 1, column: int = 1) -> None:
        self.location = SourceLocation(path, line, column)
        super().__init__(f"{path} ({line}:{column}): {message}")


def _fail(message: str, path: str) -> None:
    raise SignatureSchemaError(message, path=path)


def _mapping(value: object, path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _fail("expected an object", path)
    return value


def _text(value: object, path: str) -> str:
    if not isinstance(value, str) or not value:
        _fail("expected a non-empty string", path)
    return value


def _endpoint(value: object, path: str, *, required_name: bool) -> str | None:
    item = _mapping(value, path)
    unknown = set(item) - _ENDPOINT_FIELDS
    if unknown:
        _fail(f"unknown fields: {sorted(unknown)!r}", path)
    name = item.get("name")
    if required_name or name is not None:
        name = _text(name, f"{path}.name")
    type_name = _text(item.get("type"), f"{path}.type")
    if type_name not in _VALUE_TYPES:
        _fail(f"unsupported type {type_name!r}", f"{path}.type")
    codec = item.get("codec")
    if codec is None:
        _fail("missing explicit wire codec", f"{path}.codec")
    if isinstance(codec, Mapping):
        unknown_codec = set(codec) - {"name"}
        if unknown_codec:
            _fail(f"unknown codec fields: {sorted(unknown_codec)!r}", f"{path}.codec")
        codec = codec.get("name")
    _text(codec, f"{path}.codec")
    return name


def validate_signature_schema(schema: object) -> Mapping[str, Any]:
    """Validate and return a declarative unary-call signature mapping.

    The schema has ``name``, ``argument``, ``result``, ``protocol`` and
    ``errors`` members. Rejection errors identify the failing member in both
    their message and ``.location``.
    """
    root = _mapping(schema, "signature")
    unknown = set(root) - _TOP_LEVEL
    if unknown:
        _fail(f"unknown fields: {sorted(unknown)!r}", "signature")
    _text(root.get("name"), "signature.name")
    protocol = _text(root.get("protocol"), "signature.protocol")
    if protocol not in _PROTOCOLS:
        _fail(f"unsupported protocol {protocol!r}", "signature.protocol")
    argument = _mapping(root.get("argument"), "signature.argument")
    result = _mapping(root.get("result"), "signature.result")
    names: set[str] = set()
    for path, endpoint, required in (
        ("signature.argument", argument, True),
        ("signature.result", result, False),
    ):
        name = _endpoint(endpoint, path, required_name=required)
        if name is not None:
            if name in names:
                _fail(f"duplicate name {name!r}", f"{path}.name")
            names.add(name)
    errors = root.get("errors", [])
    if isinstance(errors, (str, bytes, bytearray)) or not isinstance(errors, Sequence):
        _fail("expected an array", "signature.errors")
    for index, error in enumerate(errors):
        item = _mapping(error, f"signature.errors[{index}]")
        unknown_error = set(item) - {"name", "code", "message"}
        if unknown_error:
            _fail(f"unknown fields: {sorted(unknown_error)!r}", f"signature.errors[{index}]")
        error_name = _text(item.get("name", item.get("code")), f"signature.errors[{index}].name")
        if error_name in names:
            _fail(f"duplicate name {error_name!r}", f"signature.errors[{index}].name")
        names.add(error_name)
    return root

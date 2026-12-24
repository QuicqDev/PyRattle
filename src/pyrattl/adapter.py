"""Explicit, unary Python adapters for JSON-speaking programs."""

import json
from collections.abc import Callable
from typing import Generic, TypeVar

from . import Program

_Arg = TypeVar("_Arg", str, int, bool)
_Result = TypeVar("_Result", str, int, bool)


class Adapter(Generic[_Arg, _Result]):
    """Bind a Program to exact scalar types and a pair of protocol codecs."""

    def __init__(
        self,
        program: Program,
        argument_type: type[_Arg],
        return_type: type[_Result],
        *,
        encode: Callable[[_Arg], object],
        decode: Callable[[_Arg, object], _Result],
    ) -> None:
        for role, annotation in (("argument", argument_type), ("return", return_type)):
            if (
                annotation is not str
                and annotation is not int
                and annotation is not bool
            ):
                raise TypeError(f"unsupported {role} annotation: {annotation!r}")
        if not callable(encode) or not callable(decode):
            raise TypeError("encode and decode must be callable")
        self._program = program
        self._argument_type = argument_type
        self._return_type = return_type
        self._encode = encode
        self._decode = decode

    def __call__(self, value: _Arg, /) -> _Result:
        if type(value) is not self._argument_type:
            raise TypeError(f"expected argument of type {self._argument_type.__name__}")
        payload = self._encode(value)
        reply = self._exchange(payload)
        result = self._decode(value, reply)
        if type(result) is not self._return_type:
            raise TypeError(
                f"expected return value of type {self._return_type.__name__}"
            )
        return result

    def _exchange(self, payload: object) -> object:
        return self._program.run_json(payload)


_SIGNATURE_TYPES = {str, int, bool}
_SIGNATURE_TYPE_NAMES = {"str": str, "int": int, "bool": bool}


def validate_signature_schema(schema: object) -> None:
    """Validate a small declarative schema for a typed JSON signature.

    A schema is a mapping with ``parameters`` (a sequence of ``name``, ``type``
    and optional ``codec`` mappings), ``return_type``, and optional ``codecs``.
    The validator deliberately checks structure only and does not execute codecs.
    """
    from collections.abc import Mapping, Sequence

    if not isinstance(schema, Mapping):
        raise TypeError("signature schema must be a mapping")
    unknown = set(schema) - {"parameters", "return_type", "codecs"}
    if unknown:
        raise ValueError(f"unknown signature schema fields: {sorted(unknown)!r}")
    parameters = schema.get("parameters", ())
    if isinstance(parameters, (str, bytes, bytearray)) or not isinstance(
        parameters, Sequence
    ):
        raise TypeError("signature schema parameters must be a sequence")
    names: set[str] = set()
    codecs = schema.get("codecs", {})
    if not isinstance(codecs, Mapping):
        raise TypeError("signature schema codecs must be a mapping")
    for codec_name, codec in codecs.items():
        if not isinstance(codec_name, str) or not codec_name:
            raise TypeError("codec names must be non-empty strings")
        if not isinstance(codec, Mapping):
            raise TypeError(f"codec {codec_name!r} must be a mapping")
        unknown_codec = set(codec) - {"encode", "decode"}
        if unknown_codec:
            raise ValueError(
                f"unknown fields for codec {codec_name!r}: {sorted(unknown_codec)!r}"
            )
        if set(codec) != {"encode", "decode"} or not all(
            callable(codec[field]) for field in ("encode", "decode")
        ):
            raise TypeError(f"codec {codec_name!r} requires callable encode and decode")

    def check_type(value: object, role: str) -> None:
        if isinstance(value, str):
            value = _SIGNATURE_TYPE_NAMES.get(value)
        if value not in _SIGNATURE_TYPES:
            raise TypeError(f"unsupported {role} type: {value!r}")

    for parameter in parameters:
        if not isinstance(parameter, Mapping):
            raise TypeError("signature parameters must be mappings")
        if set(parameter) - {"name", "type", "codec"}:
            raise ValueError("unknown signature parameter fields")
        name = parameter.get("name")
        if not isinstance(name, str) or not name:
            raise TypeError("signature parameter names must be non-empty strings")
        if name in names:
            raise ValueError(f"duplicate signature parameter name: {name!r}")
        names.add(name)
        if "type" not in parameter:
            raise ValueError(f"missing type for signature parameter {name!r}")
        check_type(parameter["type"], f"parameter {name!r}")
        if "codec" in parameter and parameter["codec"] not in codecs:
            raise ValueError(f"unknown codec: {parameter['codec']!r}")
    if "return_type" not in schema:
        raise ValueError("signature schema requires return_type")
    check_type(schema["return_type"], "return")


class _ByteCountV1(Adapter[str, int]):
    def _exchange(self, payload: object) -> bytes:
        # v1 requires exact stdout framing and empty stderr.
        frame = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
        if len(frame) > 4096:
            raise ValueError("v1 request exceeds 4096 bytes")
        result = self._program.run_bytes(input=frame)
        if result.stderr:
            raise ValueError("expected empty stderr from v1 program")
        return result.stdout


def _count(text: str, reply: object) -> int:
    for code in ("invalid_request", "too_large"):
        if reply == f'[1, "error", "{code}"]\n'.encode("ascii"):
            raise ValueError(f"v1 program rejected request: {code}")
    count = len(text.encode("utf-8"))
    if reply != f'[1, "ok", {count}]\n'.encode("ascii"):
        raise ValueError("expected exact v1 response with the UTF-8 byte count")
    return count


def byte_count_v1(program: Program) -> Adapter[str, int]:
    """Bind the v1 byte-count example to a checked str -> int call."""
    return _ByteCountV1(program, str, int, encode=lambda text: [1, text], decode=_count)

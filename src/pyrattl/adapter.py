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

"""Offline gallery checks using recorded wire data and an injected fake.

A v1 batch is {"version": 1, "cases": [{id, mode, request, expected, exit}, ...]}.
Both payloads are strings: canonical standard base64 for bytes, literal UTF-8
for text, and serialized JSON for json. Up to 64 cases of 64 KiB per wire
field are accepted. Results never attest to a native build or execution.
"""

import base64
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Literal, NoReturn, cast

__all__ = ["CaseResult", "run_cases"]

_MAX_BYTES = 65536
_MAX_CASES = 64
_Category = Literal["match", "exit", "bytes", "text", "json", "runner"]


@dataclass(frozen=True)
class CaseResult:
    """A payload-free comparison with fixed synthetic provenance."""

    id: str
    category: _Category
    provenance: Literal["fake"] = field(default="fake", init=False)

    @property
    def passed(self) -> bool:
        return self.category == "match"


def _reject_constant(_: str) -> NoReturn:
    raise ValueError


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _validate_json(value: object, depth: int = 0) -> None:
    if depth >= 64 and isinstance(value, (dict, list)):
        raise ValueError
    if isinstance(value, str):
        value.encode("utf-8")  # Reject escaped lone surrogates too.
    elif isinstance(value, dict):
        for key, item in value.items():
            key.encode("utf-8")
            _validate_json(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _validate_json(item, depth + 1)


def _compare_value(mode: str, data: bytes) -> object:
    if type(data) is not bytes or len(data) > _MAX_BYTES:
        raise ValueError
    if mode == "bytes":
        return data
    text = data.decode("utf-8")
    if mode == "text":
        return text.replace("\r\n", "\n").replace("\r", "\n")
    # Tag numbers so Python cannot equate true with 1 or false with 0.
    value = json.loads(
        text,
        object_pairs_hook=_unique,
        parse_constant=_reject_constant,
        parse_int=lambda token: (int, Decimal(token)),
        parse_float=lambda token: (float, Decimal(token)),
    )
    _validate_json(value)
    return value


def _wire(mode: str, value: object) -> bytes:
    if type(value) is not str:
        raise ValueError
    if mode == "bytes":
        if len(value) > 4 * ((_MAX_BYTES + 2) // 3):
            raise ValueError
        data = base64.b64decode(value, validate=True)
        if base64.b64encode(data).decode("ascii") != value:
            raise ValueError
        return data
    if len(value) > _MAX_BYTES:
        raise ValueError
    return value.encode("utf-8")


@dataclass(frozen=True)
class _Case:
    id: str
    mode: Literal["bytes", "text", "json"]
    request: bytes
    expected: object
    exit: int


def _prepare(batch: object) -> list[_Case]:
    if type(batch) is not dict or batch.keys() != {"version", "cases"}:
        raise ValueError
    batch = cast(dict[str, object], batch)
    version, records = batch["version"], batch["cases"]
    if type(version) is not int or version != 1:
        raise ValueError
    if type(records) is not list or len(records) > _MAX_CASES:
        raise ValueError

    prepared = []
    seen = set()
    for record in records:
        if type(record) is not dict or record.keys() != {
            "id",
            "mode",
            "request",
            "expected",
            "exit",
        }:
            raise ValueError
        record = cast(dict[str, object], record)
        name, mode, code = record["id"], record["mode"], record["exit"]
        if (
            type(name) is not str
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", name)
            or name in seen
            or type(mode) is not str
            or mode not in ("bytes", "text", "json")
            or type(code) is not int
            or not 0 <= code <= 255
        ):
            raise ValueError
        seen.add(name)
        request = _wire(mode, record["request"])
        _compare_value(mode, request)
        expected = _compare_value(mode, _wire(mode, record["expected"]))
        prepared.append(_Case(name, mode, request, expected, code))
    return prepared


def run_cases(
    cases: object, runner: Callable[[str, bytes], tuple[bytes, int]]
) -> list[CaseResult]:
    """Validate the whole batch, then call runner(mode, stdin) -> (stdout, exit).

    Preserve request framing. Compare text with universal newlines and JSON by
    value, ignoring object key order but preserving array order and scalar types.
    Exit mismatches take precedence over output mismatches.
    """
    try:
        prepared = _prepare(cases)
    except (ValueError, InvalidOperation, RecursionError):
        raise ValueError("invalid gallery batch") from None

    results = []
    for case in prepared:
        try:
            output, code = runner(case.mode, case.request)
        except Exception:  # noqa: BLE001 - fake errors may contain payloads
            results.append(CaseResult(case.id, "runner"))
            continue
        category: _Category = "match"
        if type(code) is not int or type(output) is not bytes:
            category = "runner"
        elif code != case.exit:
            category = "exit"
        else:
            try:
                if _compare_value(case.mode, output) != case.expected:
                    category = case.mode
            except (ValueError, InvalidOperation, RecursionError):
                category = case.mode
        results.append(CaseResult(case.id, category))
    return results

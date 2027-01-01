"""Replay an independently authenticated build-service snapshot offline.

The service emits {"complete": true, "records": [{"action": <Action v1>,
"exit_code": 0, "cache_hit": false}, ...]}. Completeness and authenticity
must be established by the trusted job. No local output or lookup argument
supplies missing evidence. A record match alone grants no proof verdict.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from types import MappingProxyType
from typing import Any

from pyrattl._actions import ActionRecord, _plain_data
from pyrattl._execution_index import Execution

Identity = tuple[str, str, str, str]


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate service field")
    return result


def _snapshot(action: ActionRecord) -> str:
    data = {field.name: getattr(action, field.name) for field in fields(action)}
    return json.dumps(_plain_data(data), sort_keys=True, allow_nan=False)


@dataclass(frozen=True, slots=True, init=False)
class InvocationIndex:
    """Read-only configured actions. Reject incomplete or ambiguous logs."""

    _records: Mapping[Identity, tuple[str, int, bool]]

    def __init__(self, service_output: bytes) -> None:
        data = json.loads(service_output, object_pairs_hook=_unique)
        if not isinstance(data, dict) or data.get("complete") is not True:
            raise ValueError("Incomplete service log")
        if data.keys() - {"complete", "records"}:
            raise ValueError("Unexpected service envelope fields")
        rows = data.get("records")
        if not isinstance(rows, list) or not rows:
            raise ValueError("Missing service records")

        records: dict[Identity, tuple[str, int, bool]] = {}
        seen: set[str] = set()
        for number, row in enumerate(rows):
            try:
                if not isinstance(row, dict) or set(row) != {
                    "action",
                    "exit_code",
                    "cache_hit",
                }:
                    raise ValueError("Unexpected service fields")
                action = ActionRecord(**row["action"])
                code, hit = row["exit_code"], row["cache_hit"]
                identity = action.identity
                execution_id = action.validation["execution_id"]
                if (
                    identity[3] == "none"
                    or not isinstance(execution_id, str)
                    or not execution_id.strip()
                    or type(code) is not int
                    or type(hit) is not bool
                ):
                    raise ValueError("Missing execution identity or outcome")
                snapshot = _snapshot(action)
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"Invalid service record {number}") from None
            if identity in records or execution_id in seen:
                raise ValueError(f"Ambiguous service record {number}")
            seen.add(execution_id)
            records[identity] = snapshot, code, hit
        object.__setattr__(self, "_records", MappingProxyType(records))

    def lookup(self, identity: Identity) -> Execution | None:
        """Decode a detached copy exclusively from recorded service data."""
        entry = self._records.get(identity)
        if entry is None:
            return None
        snapshot, code, hit = entry
        return Execution(ActionRecord(**json.loads(snapshot)), code, hit)

    def gaps(
        self, expected: Iterable[ActionRecord]
    ) -> tuple[tuple[Identity, str], ...]:
        """Compare full Action v1 expectations without echoing sensitive values."""
        gaps = []
        for action in expected:
            key = action.identity
            entry = self._records.get(key)
            if entry is None:
                gaps.append((key, "missing invocation"))
            elif entry[0] != _snapshot(action):
                gaps.append((key, "record differs"))
        return tuple(gaps)

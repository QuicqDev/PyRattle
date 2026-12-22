"""Shared JSON decoding for Bazel Build Event Protocol records."""

import json
from collections.abc import Iterator

_Object = dict[str, object]


def _unique_fields(pairs: list[tuple[str, object]]) -> _Object:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON field in Bazel event")
    return fields


def _object(value: object) -> _Object:
    if not isinstance(value, dict):
        raise TypeError("Expected a Bazel event object")
    return value


def decode_event(line: str) -> _Object:
    return _object(json.loads(line, object_pairs_hook=_unique_fields))


def _records(events: bytes) -> Iterator[tuple[str, _Object, str, _Object]]:
    """Check Bazel's announced event graph, independent of JSON field order."""
    announced: set[str] = set()
    seen: set[str] = set()
    last = False
    for line in events.splitlines():
        record = decode_event(line.decode("utf-8"))
        identity = _object(record.get("id"))
        key = json.dumps(identity, sort_keys=True)
        if last or len(identity) != 1 or key in seen or (seen and key not in announced):
            raise ValueError("Unexpected Bazel event")
        kind, value = next(iter(identity.items()))
        if (not seen) != (kind == "started") or (kind == "started" and value != {}):
            raise ValueError("Invalid Bazel start")
        seen.add(key)
        children = record.get("children", [])
        if not isinstance(children, list):
            raise TypeError("Invalid Bazel children")
        announced.update(
            json.dumps(_object(child), sort_keys=True) for child in children
        )
        marker = record.get("lastMessage", False)
        if not isinstance(marker, bool):
            raise TypeError("Invalid last message marker")
        last = marker
        fields = record.keys() - {"id", "children", "lastMessage"}
        if len(fields) != 1:
            raise ValueError("Expected one Bazel payload")
        payload = fields.pop()
        yield kind, _object(value), payload, _object(record[payload])
    if not last or announced - seen:
        raise ValueError("Incomplete Bazel stream")

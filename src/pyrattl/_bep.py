"""Shared JSON decoding for Bazel Build Event Protocol records."""

import json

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

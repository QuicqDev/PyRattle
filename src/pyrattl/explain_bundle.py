"""Combine compiler guidance and safe project locations without retaining stderr."""

import json
from collections.abc import Iterable
from itertools import islice
from pathlib import Path

from .compiler_diagnostics import Diagnostic
from .explain_catalog import hint
from .explain_compiler import compiler_hint
from .explain_notes import group_notes
from .locations import export_locations

__all__ = ["explain_records"]

_LIMIT = 100


def explain_records(
    records: Iterable[Diagnostic], root: str | Path
) -> dict[str, object]:
    """Return a version 1 bundle with one item per retained diagnostic.

    Indices refer to the original input, including records without safe locations.
    Only primary items link to notes, and only within the retained prefix.
    """
    prefix = list(islice(records, _LIMIT + 1))
    truncated = len(prefix) > _LIMIT
    if truncated:
        prefix.pop()

    positions = json.loads(export_locations(prefix, root=root))["diagnostics"]
    items: list[dict[str, object]] = []
    for index, record in enumerate(prefix):
        item: dict[str, object] = {
            "index": index,
            "hint_id": compiler_hint(record).id,
            "related": [],
        }
        position = positions[index]
        if "path" in position:
            item["location"] = {
                key: position[key]
                for key in ("path", "line", "column")
                if key in position
            }
        items.append(item)

    unknown = hint("unknown").id
    for group in group_notes(prefix):
        primary = items[group.primary_index]
        primary["related"] = list(group.related_indices)
        if primary["hint_id"] == unknown:
            primary["hint_id"] = group.hint_id

    return {"version": 1, "items": items, "truncated": truncated}

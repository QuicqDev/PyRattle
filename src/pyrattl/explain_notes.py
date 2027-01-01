"""Associate compiler notes by position without interpreting source text."""

from collections.abc import Iterable
from dataclasses import dataclass

from .compiler_diagnostics import Diagnostic
from .explain_catalog import hint

__all__ = ["Group", "group_notes"]


@dataclass(frozen=True, slots=True)
class Group:
    """Original zero-based indices and a catalog hint for the primary record."""

    primary_index: int
    related_indices: tuple[int, ...]
    hint_id: str


def group_notes(records: Iterable[Diagnostic]) -> tuple[Group, ...]:
    """Attach consecutive notes to the preceding error in parser order.

    Each orphan note or unclassified record stands alone and ends association.
    Proximity supplies context only, so leave the cause open for review.
    """
    review = hint("compiler.unknown").id
    groups: list[Group] = []
    primary: int | None = None
    related: list[int] = []
    for index, record in enumerate(records):
        if primary is not None:
            if record.severity == "note":
                related.append(index)
                continue
            groups.append(Group(primary, tuple(related), review))
            related.clear()
            primary = None

        if record.severity == "error":
            primary = index
        else:
            groups.append(Group(index, (), review))

    if primary is not None:
        groups.append(Group(primary, tuple(related), review))
    return tuple(groups)

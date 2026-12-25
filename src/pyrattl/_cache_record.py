"""Offline cache provenance for checked binaries. No live lookup or verdict."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path

from ._actions import ActionRecord, PlannedAction
from ._chain import bind_checked_binary
from ._execution_index import Execution, ExecutionIndex


def bind_cached_binary(
    plan: ActionRecord,
    actions: Iterable[PlannedAction],
    *,
    workspace: str,
    invocation: str,
    installed: Mapping[str, Path],
    trusted_records: Iterable[Execution] = (),
    complete: bool = False,
    execution_index: ExecutionIndex | None = None,
) -> str:
    """Bind a warm hit to the original uncached execution or raise ValueError.

    Supply the current independent plan and graph and a complete authenticated
    log covering both executions. The hit's producer.cache_producer names the
    original validation.execution_id directly. An intermediate hit cannot
    stand in for the execution that actually ran the checks.
    """
    if complete is not True:
        raise ValueError("Incomplete cache evidence")
    try:
        records = tuple(trusted_records)
    except (OSError, TypeError) as exc:
        raise ValueError("Unavailable cache evidence") from exc

    index = ExecutionIndex(trusted_records=records, complete=complete)
    origin_id = plan.producer.get("cache_producer")
    if not origin_id or index.lookup(plan) != "succeeded":
        raise ValueError("Missing successful cache record")

    # The index rejects duplicate configured identities and execution IDs.
    hit = next(record for record in records if record.action.identity == plan.identity)
    origin = next(
        (r for r in records if r.action.validation["execution_id"] == origin_id),
        None,
    )
    if (
        hit.cache_hit is not True
        or origin is None
        or origin.cache_hit is not False
        or "cache_producer" in origin.action.producer
    ):
        raise ValueError("Missing original uncached producer")

    # Ask the index to compare the entire current binding against the original
    # log entry. Only the invocation, execution ID and cache reference vary.
    producer = dict(plan.producer)
    del producer["cache_producer"]
    expected_origin = replace(
        plan,
        invocation=origin.action.invocation,
        producer=producer,
        validation={**plan.validation, "execution_id": origin_id},
    )
    if index.lookup(expected_origin) != "succeeded" or (
        execution_index is not None
        and (
            execution_index.lookup(plan) != "succeeded"
            or execution_index.lookup(expected_origin) != "succeeded"
        )
    ):
        raise ValueError("Original execution does not match the current action")

    return bind_checked_binary(
        plan,
        actions,
        index,
        workspace=workspace,
        invocation=invocation,
        installed=installed,
    )

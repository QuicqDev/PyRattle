"""Offline execution evidence for a configured action.

The caller authenticates the log and its completeness independently of the
plan. Never construct a trusted log from aquery, console output, or the files
under review. Even a successful execution is not a proof verdict.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from ._actions import ActionRecord, _plain_data

Status = Literal["succeeded", "failed", "unknown"]


@dataclass(frozen=True)
class Execution:
    """One independently recorded terminal event, including cache reuse."""

    action: ActionRecord
    exit_code: int | None
    cache_hit: bool | None


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def _digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch("[0-9a-fA-F]{64}", value) is not None


def _publication_complete(action: ActionRecord) -> bool:
    outputs = action.publication.get("outputs")
    lengths = action.publication.get("lengths")
    return (
        _text(action.publication.get("action_key"))
        and action.publication.get("executable") in action.sha256
        and isinstance(lengths, Mapping)
        and set(lengths) == set(action.sha256)
        and all(type(size) is int and size >= 0 for size in lengths.values())
        and action.publication.get("output_group") == "default"
        and isinstance(outputs, (tuple, list))
        and bool(outputs)
        and all(_text(path) for path in outputs)
        and len(outputs) == len(action.sha256)
        and set(outputs) == set(action.sha256)
        and all(_digest(value) for value in action.sha256.values())
    )


def _binding(action: ActionRecord) -> str:
    """Snapshot the expected Action v1 fields, excluding terminal observations."""
    validation = dict(action.validation)
    validation.pop("events", None)
    validation.pop("result", None)
    flags = validation.get("flags")
    if not (
        all(_text(field) for field in action.identity)
        and action.identity[3] != "none"
        and _digest(action.configuration.get("digest"))
        and _text(action.producer.get("action_key"))
        and action.producer.get("mnemonic") == "RattleVerdict"
        and _text(action.producer.get("output"))
        and _digest(action.inputs.get("digest"))
        and _text(action.producer.get("toolchain"))
        and _text(action.producer.get("revision"))
        and _text(action.producer.get("rule_version"))
        and _text(action.scope.get("guarantee"))
        and _text(validation.get("execution_id"))
        and _text(validation.get("command"))
        and isinstance(flags, (tuple, list))
        and all(_text(flag) for flag in flags)
        and _publication_complete(action)
    ):
        raise ValueError("Incomplete execution binding")
    return json.dumps(
        _plain_data(
            (
                action.identity,
                action.configuration,
                action.inputs,
                action.producer,
                validation,
                action.publication,
                action.sha256,
                action.scope,
            )
        ),
        sort_keys=True,
        allow_nan=False,
    )


class ExecutionIndex:
    """Replay a complete authenticated log. Omit trusted_records if unavailable.

    Each configured action has one terminal record and each execution ID
    identifies one action. Ambiguous records cannot be resolved by log order.
    The plan supplies independent expected hashes and a digest of the full
    input set. Command and ordered flags are separate validation fields.
    """

    def __init__(
        self, *, trusted_records: Iterable[Execution] = (), complete: bool = False
    ) -> None:
        self._records: dict[tuple[str, str, str, str], tuple[str, Status] | None] = {}
        if complete is not True:
            return
        seen: dict[str, tuple[str, str, str, str]] = {}
        try:
            for record in trusted_records:
                action = record.action
                identity = action.identity
                binding = _binding(action)
                execution_id = action.validation["execution_id"]
                if identity in self._records or execution_id in seen:
                    self._records[identity] = None
                    if execution_id in seen:
                        self._records[seen[execution_id]] = None
                else:
                    self._records[identity] = binding, _status(record)
                seen[execution_id] = identity
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            # An unreadable entry could conflict with any earlier completion.
            self._records.clear()

    def lookup(self, plan: ActionRecord) -> Status:
        """Return the exit outcome only for an exact match to the plan."""
        try:
            match = self._records.get(plan.identity)
            if match is None or match[0] != _binding(plan):
                return "unknown"
            expected = "proved" if match[1] == "succeeded" else "failed"
            if (
                "events" in plan.validation and plan.validation["events"] != "complete"
            ) or (
                "result" in plan.validation and plan.validation["result"] != expected
            ):
                return "unknown"
            return match[1]
        except (AttributeError, TypeError, ValueError):
            pass
        return "unknown"


def _status(record: Execution) -> Status:
    validation = record.action.validation
    if (
        validation.get("events") != "complete"
        or type(record.exit_code) is not int
        or type(record.cache_hit) is not bool
        or record.cache_hit != ("cache_producer" in record.action.producer)
        or (
            record.cache_hit and not _text(record.action.producer.get("cache_producer"))
        )
    ):
        return "unknown"
    result = validation.get("result")
    if record.exit_code != 0:
        return "failed" if result == "failed" else "unknown"
    return "succeeded" if result == "proved" else "unknown"

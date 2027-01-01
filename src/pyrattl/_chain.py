"""Offline binding of stable installed files to trusted Action v1 evidence."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import Path

from ._actions import ActionRecord, PlannedAction, identify_producer
from ._execution_index import ExecutionIndex
from .proof import _digest


def _names(value: object) -> set[str]:
    if (
        not isinstance(value, (list, tuple))
        or not all(
            isinstance(name, str) and name.strip() and "\0" not in name
            for name in value
        )
        or len(set(value)) != len(value)
    ):
        raise ValueError("Invalid or ambiguous evidence inventory")
    return set(value)


def _check_validation(plan: ActionRecord, producer: PlannedAction) -> None:
    files = _names(plan.inputs.get("files"))
    dependencies = plan.inputs.get("dependencies")
    validation = plan.validation
    checks = _names(validation.get("required_checks"))
    if (
        not files
        or files != _names(producer.inputs)
        or not checks
        or checks != _names(validation.get("passed_checks"))
        or not isinstance(dependencies, Mapping)
        or not dependencies.keys() <= files
        or not all(
            isinstance(digest, str) and re.fullmatch("[0-9a-fA-F]{64}", digest)
            for digest in dependencies.values()
        )
        or validation.get("dependencies_complete") is not True
        or validation.get("checked_dependencies") != dependencies
    ):
        raise ValueError("Incomplete validation or dependency evidence")


def bind_checked_binary(
    plan: ActionRecord,
    actions: Iterable[PlannedAction],
    index: ExecutionIndex,
    *,
    workspace: str,
    invocation: str,
    installed: Mapping[str, Path],
) -> str:
    """Return the bound SHA-256 or raise ValueError. This grants no proof verdict.

    Supply an independent plan, authenticated complete execution index and
    graph identity. The index binds the expected checks and dependency hashes
    to the passed checks and checked (including trusted prechecked) inputs.
    An empty dependency map must be explicit. Producer sha256 and publication
    input_sha256 describe separately recorded bytes at the copy boundary.
    Map each configured default output to its stable absolute local path.
    Cache provenance beyond the index's producer identity is a separate gate.
    """
    actions = tuple(actions)
    producer = identify_producer(
        plan, actions, workspace=workspace, invocation=invocation
    )
    if index.lookup(plan) != "succeeded":
        raise ValueError("Missing successful checked execution")
    _check_validation(plan, producer)

    publication = plan.publication
    binary = publication["executable"]
    sidecar = binary + ".verdict.axioms"
    if sidecar not in publication["outputs"] and any(
        sidecar in node.outputs for node in actions
    ):
        raise ValueError("Producer assumptions sidecar was not published")
    expected = plan.sha256[binary]
    lengths = publication["lengths"]
    if (
        publication.get("input") != producer.outputs[0]
        or plan.producer.get("sha256") != expected
        or publication.get("input_sha256") != expected
        or publication.get("result") != "succeeded"
        or lengths[binary] == 0
        or installed.keys() != plan.sha256.keys()
        or len(set(installed.values())) != len(installed)
    ):
        raise ValueError("Publication does not bind the checked bytes")
    for output, path in installed.items():
        try:
            if (
                _digest(path) != plan.sha256[output].lower()
                or path.stat().st_size != lengths[output]
            ):
                raise ValueError("Installed output differs from publication")
        except OSError:
            raise ValueError("Unavailable installed output") from None
    return expected

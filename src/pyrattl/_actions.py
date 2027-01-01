"""Trace a synthetic, normalized aquery graph. No execution or proof verdict."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .project import validate_target


def _plain_data(value: Any) -> Any:
    """Detach JSON containers without coercing mapping keys to strings."""
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("Action fields require string keys")
            result[key] = _plain_data(item)
        return result
    if isinstance(value, list):
        return [_plain_data(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_plain_data(item) for item in value)
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise TypeError("Unsupported Action v1 value")


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("Missing action identity")
    return value


@dataclass(frozen=True)
class ActionRecord:
    """Action v1 supplied by the caller, with independent publication hashes.

    Workspace includes the revision. Configuration carries id and digest.
    Missing execution evidence remains unavailable even for a matching plan.
    """

    workspace: str
    invocation: str
    target: str
    configuration: Mapping[str, Any]
    inputs: Mapping[str, Any]
    producer: Mapping[str, Any]
    validation: Mapping[str, Any]
    publication: Mapping[str, Any]
    sha256: Mapping[str, str]
    scope: Mapping[str, Any]

    def __post_init__(self) -> None:
        _text(self.workspace)
        _text(self.invocation)
        validate_target(_text(self.target))
        for name in (
            "configuration",
            "inputs",
            "producer",
            "validation",
            "publication",
            "sha256",
            "scope",
        ):
            field = getattr(self, name)
            if not isinstance(field, Mapping) or not field:
                raise ValueError("Missing Action v1 field")
            object.__setattr__(self, name, _plain_data(field))
        for path, digest in self.sha256.items():
            _text(path)
            if not re.fullmatch(r"[0-9a-fA-F]{64}", _text(digest)):
                raise ValueError("Invalid publication digest")

    @property
    def identity(self) -> tuple[str, str, str, str]:
        return (
            self.workspace,
            self.invocation,
            self.target,
            _text(self.configuration.get("id")),
        )


@dataclass(frozen=True)
class PlannedAction:
    """One configured aquery node with artifact IDs resolved to exact paths.

    Inputs include transitive dep-set members. Outputs start with the primary
    output. The caller supplies the graph's workspace and invocation separately.
    """

    action_key: str
    mnemonic: str
    target: str
    configuration_id: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    aspect: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "inputs", tuple(self.inputs))
        object.__setattr__(self, "outputs", tuple(self.outputs))


def identify_producer(
    plan: ActionRecord,
    actions: Iterable[PlannedAction],
    *,
    workspace: str,
    invocation: str,
) -> PlannedAction:
    """Follow the sole publication input back to its unique planned writer.

    Accept the pinned copy rule only. The graph must belong to this invocation.
    A cache hit has the same plan and requires separate execution evidence.
    """
    _, _, target, config = plan.identity
    if (workspace, invocation) != (plan.workspace, plan.invocation) or config == "none":
        raise ValueError("Wrong graph identity")
    publication = plan.publication
    binary = _text(publication.get("executable"))
    paths = publication.get("outputs")
    sidecar = binary + ".verdict.axioms"
    if (
        publication.get("output_group") != "default"
        or not isinstance(paths, (tuple, list))
        or len(paths) != len(plan.sha256)
        or set(paths) != set(plan.sha256)
        or set(paths) not in ({binary}, {binary, sidecar})
    ):
        raise ValueError("Unexpected default output membership")

    writers: dict[str, PlannedAction] = {}
    keys: set[str] = set()
    for node in actions:
        if _text(node.action_key) in keys or not node.outputs:
            raise ValueError("Duplicate or incomplete action")
        keys.add(node.action_key)
        if node.target == target and node.configuration_id != config:
            raise ValueError("Ambiguous target configuration")
        for path in node.outputs:
            if _text(path) in writers:
                raise ValueError("Duplicate output writer")
            writers[path] = node

    publish = writers.get(binary)
    if (
        publish is None
        or publish.mnemonic != "RattlePublish"
        or publish.action_key != publication.get("action_key")
        or publish.outputs != (binary,)
        or len(publish.inputs) != 1
    ):
        raise ValueError("Missing or ambiguous binary publication")

    source = publish.inputs[0]
    producer = writers.get(source)
    if (
        producer is None
        or producer is publish
        or producer.outputs[0] != source
        or source != plan.producer.get("output")
        or producer.action_key != plan.producer.get("action_key")
        or _text(producer.mnemonic) != plan.producer.get("mnemonic")
    ):
        raise ValueError("Publication does not consume the claimed producer output")
    for node in (publish, producer):
        if node.target != target or node.configuration_id != config or node.aspect:
            raise ValueError("Configured action owner mismatch")

    proved = producer.mnemonic == "RattleVerdict"
    if source != binary + (".verdict" if proved else ".unproved"):
        raise ValueError("Substituted producer path")
    if sidecar in paths and (not proved or writers.get(sidecar) is not producer):
        raise ValueError("Unrelated assumptions output")
    return producer

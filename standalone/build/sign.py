"""Detached DSSE signing for synthetic standalone builds only.

The caller supplies an in-toto v1 statement with five named SHA-256 subjects
(wheel, payload, sbom, source, recipe) and a predicate containing namespace,
builder and workflow strings. The verifier must trust a public key separately.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

PAYLOAD_TYPE = "application/vnd.in-toto+json"
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
TEST_NAMESPACE = "https://pyrattl.invalid/standalone/test"
PREDICATE_TYPE = TEST_NAMESPACE + "/provenance/v1"
_SUBJECTS = {"wheel", "payload", "sbom", "source", "recipe"}


def _validate(statement: dict[str, Any]) -> None:
    if (
        not isinstance(statement, dict)
        or set(statement) != {"_type", "subject", "predicateType", "predicate"}
        or statement["_type"] != STATEMENT_TYPE
        or statement["predicateType"] != PREDICATE_TYPE
    ):
        raise ValueError("expected an in-toto v1 test statement")

    predicate = statement["predicate"]
    if (
        not isinstance(predicate, dict)
        or set(predicate) != {"namespace", "builder", "workflow"}
        or predicate["namespace"] != TEST_NAMESPACE
        or any(
            not isinstance(value, str) or not value.strip()
            for value in predicate.values()
        )
    ):
        raise ValueError("expected test namespace, builder and workflow")

    subjects = statement["subject"]
    if not isinstance(subjects, list):
        raise TypeError("expected an in-toto subject list")
    remaining = _SUBJECTS.copy()
    for subject in subjects:
        if (
            not isinstance(subject, dict)
            or set(subject) != {"name", "digest"}
            or not isinstance(subject["name"], str)
            or subject["name"] not in remaining
        ):
            raise ValueError("unexpected or duplicate subject")
        remaining.remove(subject["name"])
        digest = subject["digest"]
        if (
            not isinstance(digest, dict)
            or set(digest) != {"sha256"}
            or not isinstance(digest["sha256"], str)
            or not re.fullmatch("[a-f0-9]{64}", digest["sha256"])
        ):
            raise ValueError("expected a lowercase SHA-256 digest")
    if remaining:
        raise ValueError("missing required subject")


def sign(
    statement: dict[str, Any], key_provider: Callable[[], Ed25519PrivateKey]
) -> dict[str, Any]:
    """Return a JSON-ready envelope. The provider supplies an ephemeral test key."""
    payload = json.dumps(
        statement,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    # Check the exact snapshot that will be signed, before requesting the key.
    _validate(json.loads(payload))
    media = PAYLOAD_TYPE.encode("ascii")
    pae = b"DSSEv1 %d %s %d " % (len(media), media, len(payload)) + payload
    try:
        key = key_provider()
        if not isinstance(key, Ed25519PrivateKey):
            raise TypeError
        signature = key.sign(pae)
    except Exception:  # noqa: BLE001 - redact arbitrary provider errors
        signature = None
    if signature is None:
        raise RuntimeError("test signing failed")
    return {
        "payloadType": PAYLOAD_TYPE,
        "payload": base64.b64encode(payload).decode("ascii"),
        "signatures": [{"sig": base64.b64encode(signature).decode("ascii")}],
    }

"""Offline verification gate for the synthetic standalone signing profile."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .sign import PAYLOAD_TYPE, _validate


@dataclass(frozen=True)
class Policy:
    """Independent trust inputs for one signer and its allowed provenance."""

    public_key: Ed25519PublicKey
    namespace: str
    builder: str
    workflow: str
    revoked: frozenset[str]


def _decode(value: object) -> bytes:
    if not isinstance(value, str):
        raise TypeError("expected base64 text")
    return base64.b64decode(value, validate=True)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate statement field")
    return result


def verify(
    envelope: dict[str, Any], artifacts: Mapping[str, bytes], policy: Policy
) -> frozenset[str]:
    """Return verified SHA-256 hex digests or raise before installation.

    Supply immutable bytes keyed by subject name. Install only from the same
    verified bytes and let failures terminate the caller before invoking pip.
    """
    if not isinstance(policy.public_key, Ed25519PublicKey):
        raise TypeError("expected a trusted Ed25519 public key")
    if not isinstance(policy.revoked, frozenset) or any(
        not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
        for digest in policy.revoked
    ):
        raise ValueError("invalid revocation list")
    if (
        not isinstance(envelope, dict)
        or set(envelope) != {"payloadType", "payload", "signatures"}
        or envelope["payloadType"] != PAYLOAD_TYPE
    ):
        raise ValueError("invalid DSSE envelope")
    signatures = envelope["signatures"]
    if (
        not isinstance(signatures, list)
        or len(signatures) != 1
        or not isinstance(signatures[0], dict)
        or set(signatures[0]) != {"sig"}
    ):
        raise ValueError("expected one detached signature")

    payload = _decode(envelope["payload"])
    signature = _decode(signatures[0]["sig"])
    media = PAYLOAD_TYPE.encode("ascii")
    pae = b"DSSEv1 %d %s %d " % (len(media), media, len(payload)) + payload
    try:
        policy.public_key.verify(signature, pae)
    except InvalidSignature as exc:
        raise ValueError("unauthorized or invalid signature") from exc

    statement = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_object)
    _validate(statement)
    if statement["predicate"] != {
        "namespace": policy.namespace,
        "builder": policy.builder,
        "workflow": policy.workflow,
    }:
        raise ValueError("provenance does not match policy")

    expected = {
        subject["name"]: subject["digest"]["sha256"] for subject in statement["subject"]
    }
    if set(artifacts) != expected.keys():
        raise ValueError("artifact names do not match signed subjects")
    for name, digest in expected.items():
        data = artifacts[name]
        if not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"artifact digest mismatch for {name}")
        if digest in policy.revoked:
            raise ValueError(f"revoked subject: {name}")
    return frozenset(expected.values())


def install_verified(
    envelope: dict[str, Any],
    artifacts: Mapping[str, bytes],
    policy: Policy,
    installer: Callable[[bytes], object],
) -> frozenset[str]:
    """Call the installer with the exact verified bytes. Failure aborts the caller."""
    snapshot = dict(artifacts)
    digests = verify(envelope, snapshot, policy)
    installer(snapshot["wheel"])
    return digests

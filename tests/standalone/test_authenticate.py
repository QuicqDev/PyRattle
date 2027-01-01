"""Offline installer boundary checks using the real synthetic signer."""

import base64
import hashlib
from dataclasses import replace
from importlib import import_module
from unittest.mock import Mock

import pytest

from standalone.build.authenticate import Policy
from standalone.build.authenticate import install_verified as install
from standalone.build.sign import PREDICATE_TYPE, STATEMENT_TYPE, TEST_NAMESPACE, sign

Ed25519PrivateKey = import_module(
    "cryptography.hazmat.primitives.asymmetric.ed25519"
).Ed25519PrivateKey
NAMES = ("wheel", "payload", "sbom", "source", "recipe")


@pytest.fixture
def bundle():
    key = Ed25519PrivateKey.generate()
    policy = Policy(
        key.public_key(), TEST_NAMESPACE, "builder-α", "fixture.yml", frozenset()
    )
    artifacts = {name: name.encode() for name in NAMES}
    statement = {
        "_type": STATEMENT_TYPE,
        "predicateType": PREDICATE_TYPE,
        "predicate": {
            "namespace": TEST_NAMESPACE,
            "builder": "builder-α",
            "workflow": "fixture.yml",
        },
        "subject": [
            {"name": name, "digest": {"sha256": hashlib.sha256(data).hexdigest()}}
            for name, data in artifacts.items()
        ],
    }
    return sign(statement, lambda: key), artifacts, policy


def rejected(envelope, artifacts, policy, reason):
    pip = Mock()
    with pytest.raises(ValueError, match=reason):
        install(envelope, artifacts, policy, pip)
    pip.assert_not_called()


def test_verified_install(bundle):
    _, artifacts, _ = bundle
    pip = Mock()
    assert install(*bundle, pip) == frozenset(
        hashlib.sha256(data).hexdigest() for data in artifacts.values()
    )
    pip.assert_called_once_with(artifacts["wheel"])


@pytest.mark.parametrize("name", NAMES)
def test_substitution(bundle, name):
    _, artifacts, _ = bundle
    artifacts[name] = b"substitute"
    rejected(*bundle, "digest mismatch")


def test_swapped_sbom(bundle):
    _, artifacts, _ = bundle
    artifacts["sbom"], artifacts["wheel"] = artifacts["wheel"], artifacts["sbom"]
    rejected(*bundle, "digest mismatch")


@pytest.mark.parametrize("name", NAMES)
def test_revoked_subject(bundle, name):
    envelope, artifacts, policy = bundle
    revoked = frozenset({hashlib.sha256(artifacts[name]).hexdigest()})
    rejected(envelope, artifacts, replace(policy, revoked=revoked), "revoked subject")


def test_wrong_signer(bundle):
    envelope, artifacts, policy = bundle
    other = Ed25519PrivateKey.generate().public_key()
    rejected(envelope, artifacts, replace(policy, public_key=other), "signature")


@pytest.mark.parametrize("field", ["builder", "workflow", "namespace"])
def test_wrong_provenance(bundle, field):
    envelope, artifacts, policy = bundle
    rejected(envelope, artifacts, replace(policy, **{field: "other"}), "provenance")


def test_changed_payload(bundle):
    envelope, _, _ = bundle
    payload = base64.b64decode(envelope["payload"])
    envelope["payload"] = base64.b64encode(payload + b" ").decode()
    rejected(*bundle, "signature")


def test_changed_signature(bundle):
    envelope, _, _ = bundle
    envelope["signatures"][0]["sig"] = base64.b64encode(bytes(64)).decode()
    rejected(*bundle, "signature")


def test_malformed_envelope(bundle):
    envelope, _, _ = bundle
    envelope["payloadType"] = "text/plain"
    rejected(*bundle, "envelope")
    envelope["payloadType"] = "application/vnd.in-toto+json"
    envelope["signatures"] *= 2
    rejected(*bundle, "signature")
    envelope["signatures"].clear()
    rejected(*bundle, "signature")


def test_subject_coverage(bundle):
    _, artifacts, _ = bundle
    artifacts["extra"] = b"extra"
    rejected(*bundle, "artifact names")
    del artifacts["extra"], artifacts["recipe"]
    rejected(*bundle, "artifact names")


def test_invalid_revocation_list(bundle):
    envelope, artifacts, policy = bundle
    bad = replace(policy, revoked=frozenset({"truncated"}))
    rejected(envelope, artifacts, bad, "invalid revocation list")


@pytest.mark.parametrize("duplicate", [False, True])
def test_valid_signature_cannot_bypass_statement_checks(bundle, duplicate):
    envelope, artifacts, policy = bundle
    key = Ed25519PrivateKey.generate()
    payload = base64.b64decode(envelope["payload"])
    if duplicate:
        payload = b'{"subject":[],' + payload[1:]
        reason = "duplicate statement field"
    else:
        payload = payload.replace(b'"name":"sbom"', b'"name":"wheel"')
        reason = "duplicate subject"
    pae = f"DSSEv1 28 application/vnd.in-toto+json {len(payload)} ".encode() + payload
    envelope["payload"] = base64.b64encode(payload).decode()
    envelope["signatures"][0]["sig"] = base64.b64encode(key.sign(pae)).decode()
    rejected(envelope, artifacts, replace(policy, public_key=key.public_key()), reason)


def test_denied_install_exits_nonzero(tmp_path):
    import subprocess
    import sys

    marker = tmp_path / "installer-called"
    code = """
from pathlib import Path
import sys
from standalone.build.authenticate import Policy, install_verified
from standalone.build.sign import TEST_NAMESPACE
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
policy = Policy(Ed25519PrivateKey.generate().public_key(), TEST_NAMESPACE, 'b', 'w', frozenset())
install_verified({}, {}, policy, lambda data: Path(sys.argv[1]).touch())
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(marker)], check=False, capture_output=True
    )
    assert result.returncode != 0 and b"invalid DSSE envelope" in result.stderr
    assert not marker.exists()

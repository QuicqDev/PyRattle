"""Offline checks for the synthetic standalone DSSE profile."""

import base64
import hashlib
import json
from importlib import import_module
from typing import Any
from unittest.mock import Mock

import pytest

try:
    from standalone.build.sign import sign
except ModuleNotFoundError as exc:
    if exc.name != "cryptography":
        raise
    pytest.skip(
        "install cryptography for standalone signing tests", allow_module_level=True
    )

# Build-only dependency, absent from the consumer wheel and CI type environment.
Ed25519PrivateKey = import_module(
    "cryptography.hazmat.primitives.asymmetric.ed25519"
).Ed25519PrivateKey
InvalidSignature = import_module("cryptography.exceptions").InvalidSignature

NAMESPACE = "https://pyrattl.invalid/standalone/test"


@pytest.fixture
def statement() -> dict[str, Any]:
    return {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": [
            {
                "name": name,
                "digest": {"sha256": hashlib.sha256(name.encode()).hexdigest()},
            }
            for name in ("wheel", "payload", "sbom", "source", "recipe")
        ],
        "predicateType": NAMESPACE + "/provenance/v1",
        "predicate": {
            "namespace": NAMESPACE,
            "builder": "test-builder-α",
            "workflow": "fixture.yml",
        },
    }


def test_detached_signature(statement, tmp_path, monkeypatch, caplog, capsys):
    monkeypatch.chdir(tmp_path)
    key = Ed25519PrivateKey.generate()
    provider = Mock(return_value=key)
    envelope = sign(statement, provider)
    provider.assert_called_once_with()
    assert set(envelope) == {"payloadType", "payload", "signatures"}
    assert envelope["payloadType"] == "application/vnd.in-toto+json"
    (entry,) = envelope["signatures"]
    assert set(entry) == {"sig"}
    signature = base64.b64decode(entry["sig"], validate=True)
    payload = base64.b64decode(envelope["payload"], validate=True)
    assert json.loads(payload) == statement
    assert len(signature) == 64
    assert not list(tmp_path.iterdir())
    assert not caplog.records
    assert capsys.readouterr() == ("", "")

    def verify(data):
        prefix = f"DSSEv1 28 application/vnd.in-toto+json {len(data)} ".encode()
        key.public_key().verify(signature, prefix + data)

    verify(payload)
    with pytest.raises(InvalidSignature):
        key.public_key().verify(signature, payload)
    for value in [
        *(item["digest"]["sha256"] for item in statement["subject"]),
        *statement["predicate"].values(),
    ]:
        original = value.encode()
        assert payload.count(original) >= 1
        with pytest.raises(InvalidSignature):
            verify(payload.replace(original, b"x" * len(original)))


@pytest.mark.parametrize("index", range(5))
def test_missing_or_invalid_subject(statement, index):
    provider = Mock()
    subject = statement["subject"].pop(index)
    with pytest.raises(ValueError):
        sign(statement, provider)
    statement["subject"].append(statement["subject"][0])
    with pytest.raises(ValueError):
        sign(statement, provider)
    statement["subject"][-1] = subject
    subject["digest"]["sha256"] = "z" * 64
    with pytest.raises(ValueError):
        sign(statement, provider)
    provider.assert_not_called()


@pytest.mark.parametrize(
    "field,value",
    [
        ("namespace", "release"),
        ("builder", " "),
        ("workflow", None),
        ("privateKey", "secret"),
    ],
)
def test_invalid_predicate(statement, field, value):
    provider = Mock()
    statement["predicate"][field] = value
    with pytest.raises(ValueError):
        sign(statement, provider)
    provider.assert_not_called()


def test_release_predicate_type_rejected(statement):
    statement["predicateType"] = "https://example.org/release/v1"
    with pytest.raises(ValueError):
        sign(statement, Ed25519PrivateKey.generate)


def test_provider_failure(statement, tmp_path, monkeypatch, capsys, caplog):
    monkeypatch.chdir(tmp_path)
    provider = Mock(side_effect=ValueError("sensitive diagnostic"))
    with pytest.raises(RuntimeError, match="^test signing failed$") as exc:
        sign(statement, provider)
    provider.assert_called_once_with()
    assert exc.value.__context__ is None
    assert not list(tmp_path.iterdir())
    assert capsys.readouterr() == ("", "")
    assert not caplog.records


def test_provider_must_return_ed25519_key(statement):
    with pytest.raises(RuntimeError, match="^test signing failed$"):
        sign(statement, Mock(return_value=object()))

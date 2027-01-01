import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from standalone.build.reproduce import Comparison, compare
from standalone.build.wheel import WheelSpec, write


def _wheel(root: Path, epoch: int, payload: bytes = b"answer=42\n") -> Path:
    tree = root / "tree"
    (tree / "demo").mkdir(parents=True)
    (tree / "demo/__init__.py").write_bytes(payload)
    executable = tree / "demo/app"
    executable.write_bytes(b"binary")
    executable.chmod(0o755)
    return write(WheelSpec("demo", "1.0", root / "dist"), tree, epoch).wheel_path


def _run(
    root: Path,
    *,
    cache: str,
    run_id: str,
    lock: dict | None = None,
    binary: bytes = b"binary",
    epoch: int = 1700000000,
) -> Path:
    root.mkdir()
    (root / "app").write_bytes(binary)
    wheel = _wheel(root, epoch)
    (root / "lock.json").write_text(
        json.dumps(lock or {"revision": "r1", "compiler": "c1"})
    )
    (root / "run.json").write_text(
        json.dumps(
            {
                "completed": True,
                "run_id": run_id,
                "cache_id": cache,
                "input_lock": "lock.json",
                "executable": "app",
                "unsigned_wheel": str(wheel.relative_to(root)),
            }
        )
    )
    return root


def test_compare_equal_runs(tmp_path: Path):
    first = _run(tmp_path / "a", cache="cache-a", run_id="run-a")
    second = _run(tmp_path / "b", cache="cache-b", run_id="run-b")
    result = compare(first, second)
    assert result == Comparison(True, True, True, [])
    assert list(result) == [True, True, True, []]


def test_input_executable_and_wheel_differences_are_reported(tmp_path: Path):
    first = _run(tmp_path / "a", cache="cache-a", run_id="run-a")
    second = _run(
        tmp_path / "b",
        cache="cache-b",
        run_id="run-b",
        lock={"revision": "r2"},
        binary=b"changed",
        epoch=1700000002,
    )
    result = compare(first, second)
    assert not result.inputs_match
    assert not result.executable_match
    assert not result.wheel_match
    assert "inputs:lock" in result.differing_members
    assert "executable" in result.differing_members
    assert "wheel:demo/__init__.py:timestamp" in result.differing_members


def test_content_change_is_distinguished_from_timestamp_change(tmp_path: Path):
    first = _run(tmp_path / "a", cache="cache-a", run_id="run-a")
    second = _run(tmp_path / "b", cache="cache-b", run_id="run-b", epoch=1700000002)
    assert (
        "wheel:demo/__init__.py:timestamp" in compare(first, second).differing_members
    )
    third = _run(tmp_path / "c", cache="cache-c", run_id="run-c")
    wheel = next((third / "dist").glob("*.whl"))
    with zipfile.ZipFile(wheel) as source:
        entries = {info.filename: source.read(info) for info in source.infolist()}
    replacement = third / "replacement.whl"
    with zipfile.ZipFile(replacement, "w") as target:
        for name, data in entries.items():
            target.writestr(name, data.replace(b"answer=42", b"answer=43"))
    record = json.loads((third / "run.json").read_text())
    record["unsigned_wheel"] = replacement.name
    (third / "run.json").write_text(json.dumps(record))
    result = compare(first, third)
    assert "wheel:demo/__init__.py" in result.differing_members
    assert "wheel:demo/__init__.py:timestamp" not in result.differing_members


@pytest.mark.parametrize(
    "field",
    ["completed", "input_lock", "executable", "unsigned_wheel", "cache_id", "run_id"],
)
def test_missing_evidence_is_rejected(tmp_path: Path, field: str):
    root = _run(tmp_path / "a", cache="cache-a", run_id="run-a")
    evidence = json.loads((root / "run.json").read_text())
    del evidence[field]
    (root / "run.json").write_text(json.dumps(evidence))
    with pytest.raises(ValueError):
        compare(root, _run(tmp_path / "b", cache="cache-b", run_id="run-b"))


def test_cache_reuse_and_incomplete_runs_are_rejected(tmp_path: Path):
    first = _run(tmp_path / "a", cache="same", run_id="run-a")
    second = _run(tmp_path / "b", cache="same", run_id="run-b")
    with pytest.raises(ValueError, match="cache"):
        compare(first, second)
    evidence = json.loads((second / "run.json").read_text())
    evidence["cache_id"] = "different"
    evidence["completed"] = False
    (second / "run.json").write_text(json.dumps(evidence))
    with pytest.raises(ValueError, match="incomplete"):
        compare(first, second)


def test_relabelled_run_root_is_rejected(tmp_path: Path):
    root = _run(tmp_path / "a", cache="cache-a", run_id="run-a")
    evidence = json.loads((root / "run.json").read_text())
    evidence.update(root=str(root), run_id="run-b", cache_id="cache-b")
    with pytest.raises(ValueError, match="root"):
        compare(root, evidence)


@pytest.mark.parametrize(
    "raw", ["{}", "null", '{"revision":"a","revision":"b"}', '{"epoch":NaN}']
)
def test_invalid_lock_is_rejected(tmp_path: Path, raw: str):
    first = _run(tmp_path / "a", cache="cache-a", run_id="run-a")
    second = _run(tmp_path / "b", cache="cache-b", run_id="run-b")
    for root in (first, second):
        (root / "lock.json").write_text(raw)
    with pytest.raises(ValueError):
        compare(first, second)


def test_conflicting_cache_aliases(tmp_path):
    first = _run(tmp_path / "a", cache="a", run_id="a")
    second = _run(tmp_path / "b", cache="b", run_id="b")
    for root in (first, second):
        path = root / "run.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text()), cache="shared")))
    with pytest.raises(ValueError, match="cache"):
        compare(first, second)


def test_signing_gate(tmp_path):
    from hashlib import sha256
    from importlib import import_module
    from unittest.mock import Mock

    from standalone.build.authenticate import Policy, verify
    from standalone.build.reproduce import sign_rebuilds
    from standalone.build.sign import PREDICATE_TYPE, STATEMENT_TYPE, TEST_NAMESPACE

    first = _run(tmp_path / "a", cache="a", run_id="a")
    second = _run(tmp_path / "b", cache="b", run_id="b")
    key = import_module(
        "cryptography.hazmat.primitives.asymmetric.ed25519"
    ).Ed25519PrivateKey.generate()
    provider = Mock(return_value=key)
    artifacts = {
        "wheel": next((first / "dist").glob("*.whl")).read_bytes(),
        "recipe": b'{"compiler":"c1","revision":"r1"}',
        "payload": b"binary",
        "sbom": b"sbom",
        "source": b"source",
    }
    predicate = {"namespace": TEST_NAMESPACE, "builder": "fixture", "workflow": "test"}
    statement: dict[str, Any] = {
        "_type": STATEMENT_TYPE,
        "predicateType": PREDICATE_TYPE,
        "predicate": predicate,
        "subject": [
            {"name": k, "digest": {"sha256": sha256(v).hexdigest()}}
            for k, v in artifacts.items()
        ],
    }
    envelope = sign_rebuilds(first, second, statement, provider)
    assert verify(
        envelope,
        artifacts,
        Policy(key.public_key(), TEST_NAMESPACE, "fixture", "test", frozenset()),
    )
    provider.reset_mock()
    for other in (
        _run(tmp_path / "binary", cache="c", run_id="c", binary=b"drift"),
        _run(tmp_path / "time", cache="c", run_id="c", epoch=1700000002),
        _run(tmp_path / "inputs", cache="c", run_id="c", lock={"revision": "other"}),
    ):
        assert not compare(first, other)
        with pytest.raises(ValueError, match="mismatch"):
            sign_rebuilds(first, other, statement, provider)
    wrong = json.loads(json.dumps(statement))
    wrong["subject"][2]["digest"]["sha256"] = sha256(b"other").hexdigest()
    with pytest.raises(ValueError, match="statement"):
        sign_rebuilds(first, second, wrong, provider)
    for root in (first, second):
        (root / "app").write_bytes(b"other")
    with pytest.raises(ValueError, match="wheel executable"):
        sign_rebuilds(first, second, wrong, provider)
    for root in (first, second):
        (root / "app").write_bytes(b"binary")
    statement = json.loads(json.dumps(statement))
    statement["subject"][0]["digest"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="statement"):
        sign_rebuilds(first, second, statement, provider)
    provider.assert_not_called()

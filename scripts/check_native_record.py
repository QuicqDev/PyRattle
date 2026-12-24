"""Check a v1 native test JSON manifest for one run and fixture.

The source and three artifact records describe the approved inputs. Each
result records the revision and SHA-256 values observed for that test.
This checks internal agreement only. Independently verify provenance and
artifact bytes as described in docs/live-validation.md before relying on it.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

OUTCOMES = ("passed", "failed", "skipped")


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON field: {key}")
        obj[key] = value
    return obj


def fields(obj: Any, where: str, required: set[str]) -> None:
    if not isinstance(obj, dict):
        raise TypeError(f"{where}: expected an object")
    if missing := required - obj.keys():
        raise ValueError(f"{where}: missing {min(missing)}")
    if extra := obj.keys() - required:
        raise ValueError(f"{where}: unexpected {min(extra)}")


def identifier(value: Any, where: str) -> None:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"{where}: expected a nonempty trimmed string")


def validate(record: Any) -> None:
    """Validate structure and agreement, including unsuccessful outcomes."""
    artifacts = ("compiler", "fixture", "wheel")
    fields(
        record,
        "manifest",
        {
            "version",
            "run_id",
            "source",
            *artifacts,
            "limits",
            "results",
            "counts",
            "skipped",
        },
    )
    if type(record["version"]) is not int or record["version"] != 1:
        raise ValueError("expected manifest version 1")
    run_id = record["run_id"]
    identifier(run_id, "run_id")

    expected = {"run_id": run_id}
    for name in ("source", *artifacts):
        item = record[name]
        key = "revision" if name == "source" else "sha256"
        fields(item, name, {"run_id", key})
        if item["run_id"] != run_id:
            raise ValueError(f"{name}: run_id mismatch")
        pattern = r"[0-9a-f]{40}" if key == "revision" else r"[0-9a-f]{64}"
        if not isinstance(item[key], str) or not re.fullmatch(pattern, item[key]):
            raise ValueError(f"{name}: invalid {key}")
        expected[f"{name}_{key}"] = item[key]

    limits = record["limits"]
    fields(
        limits, "limits", {"cpu_seconds", "wall_seconds", "memory_bytes", "disk_bytes"}
    )
    for key, value in limits.items():
        if type(value) is not int or value <= 0:
            raise ValueError(f"limits: expected positive integer for {key}")

    results = record["results"]
    if not isinstance(results, list) or not results:
        raise ValueError("expected nonempty results array")
    outcomes = {}
    for index, result in enumerate(results):
        where = f"results[{index}]"
        fields(result, where, {"test", "outcome", *expected})
        test = result["test"]
        identifier(test, f"{where}.test")
        if test in outcomes:
            raise ValueError(f"{where}: duplicate test result")
        for key, value in expected.items():
            if result[key] != value:
                raise ValueError(f"{where}: {key} mismatch")
        if result["outcome"] not in OUTCOMES:
            raise ValueError(f"{where}: invalid outcome")
        outcomes[test] = result["outcome"]

    counts = record["counts"]
    fields(counts, "counts", {"total", *OUTCOMES})
    actual = Counter(outcomes.values())
    actual["total"] = len(outcomes)
    for key, value in counts.items():
        if type(value) is not int or value != actual[key]:
            raise ValueError(f"counts: {key} mismatch")

    skipped = record["skipped"]
    if (
        not isinstance(skipped, list)
        or not all(isinstance(test, str) for test in skipped)
        or len(skipped) != actual["skipped"]
        or set(skipped)
        != {t for t, outcome in outcomes.items() if outcome == "skipped"}
    ):
        raise ValueError("skipped tests mismatch")


def check(path: Path) -> None:
    record = json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=unique_object
    )
    validate(record)
    if record["counts"]["failed"] or record["counts"]["skipped"]:
        raise ValueError("native run contains failed or skipped tests")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        check(args.manifest)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

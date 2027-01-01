"""Collect offline redistribution records for the synthetic SPDX inventory."""

from __future__ import annotations

import re
from collections.abc import Mapping
from hashlib import sha256
from typing import Any

_LICENSES = {"MIT", "Apache-2.0", "Unlicense", "Unicode-3.0"}
_CONDITIONAL = ("notice", "changes", "source", "relinking")


def _review(
    package: Mapping[str, Any], rule: Mapping[str, Any]
) -> tuple[str, list[str]]:
    if rule.get("version") != package.get("versionInfo") or rule.get("version") in (
        None,
        "",
        "NOASSERTION",
        "NONE",
    ):
        raise ValueError("missing or stale version")

    expression = rule.get("license")
    alternatives = expression.split(" OR ") if isinstance(expression, str) else []
    if not alternatives or not _LICENSES.issuperset(alternatives):
        raise ValueError("unsupported license")
    choice = rule.get("choice", alternatives[0] if len(alternatives) == 1 else None)
    if choice not in alternatives:
        raise ValueError("missing or invalid license choice")
    if package.get("licenseDeclared", "NOASSERTION") not in ("NOASSERTION", expression):
        raise ValueError("license declaration mismatch")
    if package.get("licenseConcluded", "NOASSERTION") not in ("NOASSERTION", choice):
        raise ValueError("license choice mismatch")

    if any(type(rule.get(key)) is not bool for key in _CONDITIONAL):
        raise ValueError("incomplete duty review")
    return choice, [
        f"license-{choice}",
        "attribution",
        *(key for key in _CONDITIONAL if rule[key]),
    ]


def _verified_text(value: object, expected: object) -> str | None:
    try:
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        if (
            isinstance(value, str)
            and value.strip()
            and sha256(value.encode()).hexdigest() == expected
        ):
            return value
    except UnicodeError:
        return None
    return None


def collect(spdx: Mapping[str, Any], terms: Mapping[str, Any]) -> dict[str, Any]:
    """Return verified texts, duties and blockers. Any blocker forbids redistribution.

    Key reviewed terms by package SPDXID, which binds name, version and supplier.
    Each record pins version and license (explicit choice for OR), with
    booleans for applicable notice, changes,
    source and relinking duties. Supply independent sha256 and texts mappings
    by duty, including license-<choice> and attribution. Texts are offline UTF-8 bytes
    or strings. Source and relinking records document fulfillment for review.
    No text bundle is released on failure, even for a partially valid inventory.
    """
    texts: dict[str, str] = {}
    obligations = []
    blocked = []
    packages = spdx.get("packages", [])
    if not packages or spdx.get("distributionBlocked") or spdx.get("unknowns"):
        blocked.append(
            {"component": "inventory", "reason": "empty or blocked inventory"}
        )

    ids = set()
    for package in sorted(packages, key=lambda p: (p["name"], p.get("SPDXID", ""))):
        name = package["name"]
        identifier = package.get("SPDXID", "")
        component = {"component": name, "SPDXID": identifier}
        if not re.fullmatch(r"SPDXRef-[A-Za-z0-9.-]+", identifier) or identifier in ids:
            blocked.append({**component, "reason": "invalid or duplicate SPDXID"})
            continue
        ids.add(identifier)
        rule = terms.get(identifier)
        if not isinstance(rule, Mapping):
            blocked.append({**component, "reason": "unreviewed package"})
            continue
        try:
            choice, duties = _review(package, rule)
        except ValueError as error:
            blocked.append({**component, "reason": str(error)})
            continue

        pins = rule.get("sha256")
        supplied = rule.get("texts")
        for duty in duties:
            path = f"{identifier}/{duty}.txt"
            value = supplied.get(duty) if isinstance(supplied, Mapping) else None
            expected = pins.get(duty) if isinstance(pins, Mapping) else None
            text = _verified_text(value, expected)
            if text is not None:
                texts[path] = text
            else:
                blocked.append({**component, "reason": f"missing or altered {duty}"})
        obligations.append(
            {
                **component,
                "version": rule["version"],
                "license": rule["license"],
                "choice": choice,
                "duties": duties,
            }
        )

    inputs = {
        file["SPDXID"]
        for file in spdx.get("files", [])
        if file["SPDXID"].startswith("SPDXRef-Input-")
    }
    outputs = {file["SPDXID"] for file in spdx.get("files", [])} - inputs
    pending = outputs.copy()
    owners: dict[str, list[str]] = {}
    for relation in spdx.get("relationships", []):
        if relation["relationshipType"] == "GENERATED_FROM":
            output = relation["spdxElementId"]
            source = relation["relatedSpdxElement"]
            if output not in outputs or source not in inputs:
                blocked.append(
                    {"component": output, "reason": "undeclared GENERATED_FROM file"}
                )
            else:
                pending.discard(output)
        if relation["relationshipType"] == "CONTAINS":
            owners.setdefault(relation["relatedSpdxElement"], []).append(
                relation["spdxElementId"]
            )
        if (
            relation["relationshipType"] == "CONTAINS"
            and relation["spdxElementId"] not in ids
        ):
            blocked.append(
                {"component": relation["spdxElementId"], "reason": "missing package"}
            )

    for identifier in sorted(pending):
        blocked.append({"component": identifier, "reason": "missing GENERATED_FROM"})

    for identifier in sorted(inputs | owners.keys()):
        if identifier not in inputs or len(owners.get(identifier, [])) != 1:
            blocked.append(
                {
                    "component": identifier,
                    "reason": "missing or ambiguous input ownership",
                }
            )

    return {
        "texts": {} if blocked else texts,
        "obligations": obligations,
        "blocked": blocked,
        "distributionBlocked": bool(blocked),
    }

"""Offline SPDX 2.3 inventory for a single synthetic standalone payload."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any, TypedDict


class Lock(TypedDict):
    package: str
    version: str
    supplier: str


class UnmappedBytes(ValueError):
    """No distributable document can be emitted for these paths."""

    def __init__(self, unknowns: list[str]):
        self.unknowns = tuple(sorted(unknowns))
        super().__init__("Distribution blocked: " + "; ".join(self.unknowns))


def _digest(value: object) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _file(identifier: str, path: str, data: bytes) -> dict[str, Any]:
    return {
        "SPDXID": identifier,
        "fileName": path,
        "checksums": [
            {
                "algorithm": "SHA1",
                "checksumValue": hashlib.sha1(data, usedforsecurity=False).hexdigest(),
            },
            {"algorithm": "SHA256", "checksumValue": hashlib.sha256(data).hexdigest()},
        ],
        "licenseConcluded": "NOASSERTION",
        "licenseInfoInFiles": ["NOASSERTION"],
        "copyrightText": "NOASSERTION",
    }


def _known(value: object) -> bool:
    return (
        isinstance(value, str)
        and value.isprintable()
        and value.strip().upper()
        not in {
            "",
            "UNKNOWN",
            "NONE",
            "NOASSERTION",
        }
    )


def emit(
    link_map: Mapping[str, Mapping[str, bytes]],
    locks: Mapping[str, Lock],
    files: Mapping[str, bytes],
) -> dict[str, Any]:
    """Return a JSON-ready document or raise UnmappedBytes listing all gaps.

    files maps shipped paths to bytes. link_map maps each such path to the
    input paths and bytes used to produce it, including copied files. locks
    keys those input paths to package, version and supplier (organization name).
    Unused locks are outside this payload. The mock link map is authoritative
    for provenance, not a reconstruction of the linker or its byte offsets.
    """
    unknowns: list[str] = []
    inputs: dict[str, bytes] = {}
    if not files:
        unknowns.append("empty payload")
    for path, data in files.items():
        if not _known(path) or not isinstance(data, bytes):
            unknowns.append(f"{path}: missing packaged path or bytes")
        if not link_map.get(path):
            unknowns.append(f"{path}: no mapped inputs")
    for output, sources in link_map.items():
        if output not in files:
            unknowns.append(f"{output}: missing packaged file")
        if not isinstance(sources, Mapping):
            unknowns.append(f"{output}: invalid input mapping")
            continue
        for path, data in sources.items():
            if not _known(path) or not isinstance(data, bytes):
                unknowns.append(f"{path}: missing input path or bytes")
            if path in inputs and inputs[path] != data:
                unknowns.append(f"{path}: conflicting input bytes")
            inputs[path] = data
    for path in inputs:
        lock = locks.get(path)
        if not isinstance(lock, Mapping):
            unknowns.append(f"{path}: no lock")
        else:
            for field in ("package", "version", "supplier"):
                if not _known(lock.get(field)):
                    unknowns.append(f"{path}: unknown {field}")
    if unknowns:
        raise UnmappedBytes(unknowns)

    packages: dict[str, dict[str, Any]] = {}
    checksums: dict[str, list[str]] = {}
    entries = []
    relationships = []

    def relate(source: str, kind: str, target: str) -> None:
        relationships.append(
            {
                "spdxElementId": source,
                "relationshipType": kind,
                "relatedSpdxElement": target,
            }
        )

    for path in sorted(inputs):
        lock = locks[path]
        name, version, supplier = lock["package"], lock["version"], lock["supplier"]
        package_id = "SPDXRef-Package-" + _digest([name, version, supplier])
        packages[package_id] = {
            "SPDXID": package_id,
            "name": name,
            "versionInfo": version,
            "supplier": "Organization: " + supplier,
            "downloadLocation": "NOASSERTION",
            "filesAnalyzed": True,
            "licenseInfoFromFiles": ["NOASSERTION"],
            "licenseConcluded": "NOASSERTION",
            "licenseDeclared": "NOASSERTION",
            "copyrightText": "NOASSERTION",
        }
        input_id = "SPDXRef-Input-" + _digest(path)
        entries.append(_file(input_id, path, inputs[path]))
        checksums.setdefault(package_id, []).append(
            entries[-1]["checksums"][0]["checksumValue"]
        )
        relate(package_id, "CONTAINS", input_id)

    for identifier, hashes in checksums.items():
        # SPDX 2.3 section 7.9 uses sorted, concatenated file SHA-1 values.
        packages[identifier]["packageVerificationCode"] = {
            "packageVerificationCodeValue": hashlib.sha1(
                "".join(sorted(hashes)).encode("ascii"), usedforsecurity=False
            ).hexdigest()
        }

    for path in sorted(files):
        output_id = "SPDXRef-Output-" + _digest(path)
        entries.append(_file(output_id, path, files[path]))
        relate("SPDXRef-DOCUMENT", "DESCRIBES", output_id)
        for source in sorted(link_map[path]):
            relate(output_id, "GENERATED_FROM", "SPDXRef-Input-" + _digest(source))

    document: dict[str, Any] = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": "PyRattle standalone payload",
        "creationInfo": {
            "created": "1970-01-01T00:00:00Z",
            "creators": ["Tool: pyrattl-sbom"],
        },
        "packages": list(packages.values()),
        "files": entries,
        "relationships": relationships,
    }
    document["documentNamespace"] = "https://pyrattl.example/spdx/" + _digest(document)
    return document

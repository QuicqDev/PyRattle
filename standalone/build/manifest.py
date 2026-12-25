"""PayloadV1 wire format for standalone builds.

Libraries identify producer inputs by relative path and SHA-256. Files identify
the installed tree, including integer Unix permission bits. Array order is
preserved. Canonical JSON uses sorted keys, compact separators and UTF-8.
Paths follow case-sensitive Linux semantics. Compare Unicode code points
exactly, without case folding or Unicode normalization.
Parsing checks declarations only, without reading or staging any payload.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, fields
from itertools import pairwise
from typing import Any


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _record(
    value: Any, schema: type[PayloadV1 | Library | PayloadFile]
) -> dict[str, Any]:
    if not isinstance(value, dict) or value.keys() != {f.name for f in fields(schema)}:
        raise ValueError(f"expected exactly the fields of {schema.__name__}")
    return value


def _digest(value: str, length: int = 64) -> None:
    if not isinstance(value, str) or not re.fullmatch(rf"[0-9a-f]{{{length}}}", value):
        raise ValueError(f"expected {length} lowercase hexadecimal digits")


def _text(value: str) -> None:
    if (
        not isinstance(value, str)
        or not value.isprintable()
        or not value.strip()
        or value != value.strip()
    ):
        raise ValueError("expected nonempty, trimmed printable text")


@dataclass(frozen=True)
class _HashedPath:
    path: str
    sha256: str

    def __post_init__(self) -> None:
        _text(self.path)
        if (
            "\\" in self.path
            or ":" in self.path
            or any(
                part in ("", ".", "..") or part.endswith((" ", "."))
                for part in self.path.split("/")
            )
        ):
            raise ValueError(f"unsafe relative path: {self.path!r}")
        _digest(self.sha256)


@dataclass(frozen=True)
class Library(_HashedPath):
    """A library used by the producer."""


@dataclass(frozen=True)
class PayloadFile(_HashedPath):
    mode: int

    def __post_init__(self) -> None:
        super().__post_init__()
        if type(self.mode) is not int or not 0 <= self.mode <= 0o777:
            raise ValueError("expected integer file permissions without special bits")


@dataclass(frozen=True)
class PayloadV1:
    origin: str
    revision: str
    target: str
    compiler_sha256: str
    libraries: tuple[Library, ...]
    files: tuple[PayloadFile, ...]
    platform: str
    proof: str
    assumptions_sha256: str

    def __post_init__(self) -> None:
        if self.origin not in ("fixture", "producer"):
            raise ValueError("unknown payload origin")
        _digest(self.revision, 40)
        _digest(self.compiler_sha256)
        _digest(self.assumptions_sha256)
        for label in (self.target, self.platform, self.proof):
            _text(label)
        for entries, schema in ((self.libraries, Library), (self.files, PayloadFile)):
            if not isinstance(entries, tuple) or not entries:
                raise ValueError(f"expected nonempty {schema.__name__} inventory")
            paths = set()
            for entry in entries:
                if type(entry) is not schema or entry.path in paths:
                    raise ValueError(f"invalid or duplicate {schema.__name__}")
                paths.add(entry.path)
            # Sorting with a trailing separator puts descendants immediately
            # after their parent, even when a sibling shares its name prefix.
            prefixes = sorted(path + "/" for path in paths)
            if any(b.startswith(a) for a, b in pairwise(prefixes)):
                raise ValueError("a regular file cannot contain another file")

    @classmethod
    def from_json(cls, data: str | bytes) -> PayloadV1:
        """Reject incomplete or ambiguous records before returning a payload."""
        if isinstance(data, bytes):
            data = data.decode("utf-8")
        try:
            decoded = json.loads(data, object_pairs_hook=_unique_object)
        except RecursionError as exc:
            raise ValueError("manifest JSON is nested too deeply") from exc
        record = _record(decoded, cls)
        for key, schema in (("libraries", Library), ("files", PayloadFile)):
            if not isinstance(record[key], list) or not record[key]:
                raise ValueError(f"expected nonempty array for {key}")
            record[key] = tuple(schema(**_record(item, schema)) for item in record[key])
        return cls(**record)

    def canonical_json(self) -> bytes:
        return json.dumps(
            asdict(self), sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")

    def require_release_origin(self) -> None:
        """Necessary origin check only. Producer claims still need verification."""
        if self.origin != "producer":
            raise ValueError("fixture payloads cannot authorize release")

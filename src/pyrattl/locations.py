"""Opt-in JSON for editors consuming Project.build, test or check results.

Use export_locations(parse_diagnostics(result.command.stderr), root=project.root)
or pass result.compiler_diagnostics directly for build and check.
"""

import json
import re
from collections.abc import Iterable
from pathlib import Path

from .compiler_diagnostics import Diagnostic

__all__ = ["export_locations"]


def _relative_file(root: Path, path: str | None) -> str | None:
    if not path or not path.isprintable():
        return None
    try:
        source = (root / path).resolve(strict=True)
        relative = source.relative_to(root).as_posix()
        if not source.is_file():
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    # A POSIX filename can look like a drive path or traversal on Windows.
    if not relative.isprintable() or ":" in relative or "\\" in relative:
        return None
    return relative


def export_locations(diagnostics: Iterable[Diagnostic], *, root: str | Path) -> str:
    """Return version 1 JSON in input order, without messages or raw output.

    Unknown severity and code are null. Only existing files inside root get
    a location, with positive, one-based coordinates when available.
    """
    workspace = Path(root).resolve(strict=True)
    records = []
    for diagnostic in diagnostics:
        severity = diagnostic.severity
        code = diagnostic.code
        record: dict[str, object] = {
            "severity": severity if severity in ("error", "note", "warning") else None,
            "code": code
            if code and re.fullmatch(r"[A-Z]{1,8}[0-9]{1,10}", code)
            else None,
        }
        path = _relative_file(workspace, diagnostic.path)
        if path is not None:
            record["path"] = path
            for name, value in (
                ("line", diagnostic.line),
                ("column", diagnostic.column),
            ):
                if type(value) is int and value > 0:
                    record[name] = value
        records.append(record)
    return json.dumps({"version": 1, "diagnostics": records})

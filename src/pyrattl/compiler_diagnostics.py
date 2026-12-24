"""Read the text diagnostics emitted by Rattle's CLI."""

import re
from dataclasses import dataclass

__all__ = ["Diagnostic", "parse_diagnostics"]


@dataclass(frozen=True)
class Diagnostic:
    """A lossless stderr block with optional fields from the compiler renderer."""

    raw: bytes
    message: str
    severity: str | None = None
    path: str | None = None
    line: int | None = None
    column: int | None = None
    code: str | None = None


# The pinned renderer currently emits ``error:`` and ``note:``.  Keep those
# records exact, while accepting the code and severity spelling used by
# compatible compiler frontends (for example ``error[E0308]:`` and
# ``warning:``).  A header is recognized only at a line boundary so excerpts
# containing the same text remain part of the preceding record.
_HEADER = re.compile(
    rb"^(error|warning|note|help)(?:\[([^\]\r\n]+)\])?: ([^\r\n]+)",
    re.MULTILINE,
)
_NOTE_PREFIXES = (
    b"in the macro call at ",
    b"the borrow is at ",
    b"the move is at ",
    b"the value is at ",
)
# Bound conversion even on Python versions without a decimal digit limit.
_COORDINATE = re.compile(rb"[1-9][0-9]{0,19}")


def _location(text: bytes) -> tuple[str, int, int] | None:
    parts = text.rsplit(b":", 2)
    if len(parts) != 3:
        return None
    path, line, column = parts
    if not (_COORDINATE.fullmatch(line) and _COORDINATE.fullmatch(column)):
        return None
    if not path.strip() or any(byte < 32 or byte == 127 for byte in path):
        return None
    try:
        return path.decode("utf-8"), int(line), int(column)
    except UnicodeDecodeError:
        return None


def _record(raw: bytes, header: re.Match[bytes] | None) -> Diagnostic:
    if header is None:
        return Diagnostic(raw, raw.decode("utf-8", errors="replace"))

    severity = header[1].decode("ascii")
    code = header[2].decode("utf-8", errors="replace") if header[2] else None
    message = header[3]
    location = None
    if severity in {"error", "warning", "help"}:
        rest = raw.partition(b"\n")[2]
        arrow = rest.partition(b"\n")[0].removesuffix(b"\r").lstrip(b" ")
        if arrow.startswith(b"--> "):
            location = _location(arrow[4:])
    else:
        for prefix in _NOTE_PREFIXES:
            if message.startswith(prefix):
                location = _location(message[len(prefix) :])
                break

    decoded = message.decode("utf-8", errors="replace")
    if location is None:
        return Diagnostic(raw, decoded, severity, code=code)
    return Diagnostic(raw, decoded, severity, *location, code)


def parse_diagnostics(stderr: bytes) -> tuple[Diagnostic, ...]:
    """Split captured stderr into ordered blocks, preserving all bytes in raw.

    Text before the first recognized header becomes an unclassified record.
    Subsequent excerpts and unknown lines stay with the preceding header.
    """
    records: list[Diagnostic] = []
    previous: re.Match[bytes] | None = None
    start = 0
    for header in _HEADER.finditer(stderr):
        if header.start() > start:
            records.append(_record(stderr[start : header.start()], previous))
        previous = header
        start = header.start()
    if start < len(stderr):
        records.append(_record(stderr[start:], previous))
    return tuple(records)

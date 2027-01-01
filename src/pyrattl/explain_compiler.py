"""Suggest a next step from an exact Rattle compiler error header."""

from dataclasses import replace

from .compiler_diagnostics import Diagnostic
from .explain_catalog import Hint, hint

__all__ = ["compiler_hint"]

# Keep the catalog guidance while identifying the specific compiler rule.
_RULES = {
    "expected a name": replace(hint("compiler.syntax"), id="syntax.name"),
    "expected one source file": replace(
        hint("compiler.invocation"), id="invocation.source_count"
    ),
}


def compiler_hint(diagnostic: Diagnostic) -> Hint:
    """Match only a parsed error corroborated by the original header bytes."""
    rule = _RULES.get(diagnostic.message)
    if diagnostic.severity != "error" or rule is None:
        return hint("unknown")

    # The parser stops at any CR, even when it hides more text before LF.
    header = b"error: " + diagnostic.message.encode("ascii")
    if diagnostic.raw == header or diagnostic.raw.startswith(
        (header + b"\n", header + b"\r\n")
    ):
        return rule
    return hint("unknown")

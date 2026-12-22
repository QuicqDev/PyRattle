"""Bounded inspection of explicit Rattle function clauses in a source file."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from stat import S_ISREG
from typing import Literal

_MAX_BYTES = 2**20
_MAX_CLAUSES = 4096
_MAX_DEPTH = 256


@dataclass(frozen=True)
class ContractClause:
    """Exact spelling and one-based Unicode position of a clause keyword."""

    function: str
    kind: str
    text: str
    line: int
    column: int


@dataclass(frozen=True)
class ContractReport:
    """Evidence from the requested path alone, without any build association."""

    source: Path
    status: Literal["present", "empty", "partial", "unavailable", "failed"]
    clauses: tuple[ContractClause, ...] = ()
    reason: str | None = None
    provenance: Literal["source"] = "source"
    target: str | None = None


class _Partial(Exception):
    pass


# compiler/syntax/src/parser/{types,signatures}.rt at 3237c149
_WORDS = {"always", "canceled", "panics_only_if", "spec", "total_if"}
_KEYWORDS = {"requires", "ensures", "ghost"}
_RAW = re.compile(r'b?r(#*)"')
_TOKEN = re.compile(r"\w+|'\w+|->|::|.", re.DOTALL)
_TRIVIA = re.compile(r"\s+|//[^\n]*")
_PAIRS = {"(": ")", "[": "]", "{": "}"}


def _check_depth(depth: int) -> None:
    if depth > _MAX_DEPTH:
        raise _Partial("nesting limit exceeded")


class _Scanner:
    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.start = 0
        self.clauses: list[ContractClause] = []
        self.line = 1
        self.line_start = 0
        self.located = 0

    def comment(self, opening: str, closing: str) -> None:
        self.pos += 2
        depth = 1
        while depth:
            if self.pos >= len(self.text):
                raise _Partial("unclosed block comment")
            if self.text.startswith(opening, self.pos):
                depth += 1
                _check_depth(depth)
            elif self.text.startswith(closing, self.pos):
                depth -= 1
            else:
                self.pos += 1
                continue
            self.pos += 2

    def quoted(self, end: str, *, antt: bool = False) -> None:
        self.pos += 1
        while self.pos < len(self.text):
            char = self.text[self.pos]
            self.pos += 1
            if char == end:
                return
            if antt and char == "\n":
                break
            if char == "\\" and end != "»":
                self.pos += 1
        raise _Partial("unclosed quoted text")

    def token(self) -> str:
        """Consume a Rattle token, leaving the cursor just past its spelling."""
        text = self.text
        while self.pos < len(text):
            if match := _TRIVIA.match(text, self.pos):
                self.pos = match.end()
            elif text.startswith("/*", self.pos):
                self.comment("/*", "*/")
            else:
                break
        self.start = self.pos
        if self.pos >= len(text):
            return ""
        if raw := _RAW.match(text, self.pos):
            closing = '"' + raw.group(1)
            end = text.find(closing, raw.end())
            if end < 0:
                raise _Partial("unclosed raw string")
            self.pos = end + len(closing)
            return '"'
        char = text[self.pos]
        if char == '"' or (
            char == "'"
            and (text.startswith("'\\", self.pos) or text.startswith("'", self.pos + 2))
        ):
            self.quoted(char)
            return '"'
        match = _TOKEN.match(text, self.pos)
        assert match is not None
        self.pos = match.end()
        return match.group()

    def antt(self) -> None:
        """Consume the interior and closing brace using Antt lexical rules."""
        depth = 1
        gap = True
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if self.text.startswith("{-", self.pos):
                self.comment("{-", "-}")
                gap = True
            elif gap and self.text.startswith("--", self.pos):
                end = self.text.find("\n", self.pos)
                if end == -1:
                    break
                self.pos = end + 1
                gap = True
            elif char in '"«':
                self.quoted("»" if char == "«" else '"', antt=True)
                gap = True
            elif gap and self.text.startswith("b'", self.pos):
                self.pos += 1
                self.quoted("'", antt=True)
                gap = False
            else:
                self.pos += 1
                gap = char in " \n(){}.;,@⦃⦄"
                if char == "{":
                    depth += 1
                    _check_depth(depth)
                elif char == "}":
                    depth -= 1
                    if not depth:
                        return
        raise _Partial("unclosed Antt block")

    def group(self, opening: str) -> None:
        stack = [_PAIRS[opening]]
        previous = ""
        while stack:
            token = self.token()
            if previous == "ghost" and token == "{":
                self.antt()
            elif token in _PAIRS:
                stack.append(_PAIRS[token])
                _check_depth(len(stack))
            elif not token or (token in _PAIRS.values() and stack.pop() != token):
                raise _Partial("unbalanced Rattle delimiters")
            previous = token

    def clause(self, function: str, kind: str) -> None:
        if len(self.clauses) >= _MAX_CLAUSES:
            raise _Partial("clause limit exceeded")
        start = self.start
        token = self.token()
        if kind == "ghost":
            if not token.isidentifier() or self.token() != ":":
                raise _Partial("expected ghost parameter and colon")
            token = self.token()
        elif kind == "for":
            if token != '"':
                raise _Partial("expected quoted for clause")
            token = self.token()
        else:
            if token == "*" and kind in {"requires", "ensures"}:
                token = self.token()
            if token.isidentifier():
                token = self.token()
        if token != "{":
            raise _Partial(f"expected braced {kind} clause")
        self.antt()
        # Scan disjoint intervals even on files containing many short clauses.
        self.line += self.text.count("\n", self.located, start)
        newline = self.text.rfind("\n", self.located, start)
        if newline >= 0:
            self.line_start = newline + 1
        self.located = start
        self.clauses.append(
            ContractClause(
                function,
                kind,
                self.text[start : self.pos],
                self.line,
                start - self.line_start + 1,
            )
        )

    def starts_clause(self, token: str, previous: str) -> bool:
        if token in _KEYWORDS:
            return True
        if previous in {"->", "::", "&", "mut", "const"}:
            return False
        if token not in _WORDS and token != "for":
            return False
        # Contextual words can also be type names or higher-ranked binders.
        start, pos = self.start, self.pos
        following = self.token()
        self.start, self.pos = start, pos
        if token == "for":
            return following == '"'
        return following == "{" or following.isidentifier()

    def function(self, name: str) -> None:
        token = self.token()
        if token == "<":
            depth = 1
            while depth:
                token = self.token()
                if token == "<":
                    depth += 1
                    _check_depth(depth)
                elif token == ">":
                    depth -= 1
                elif token in _PAIRS:
                    self.group(token)
                elif not token or token == ";":
                    raise _Partial("unclosed generic parameters")
            token = self.token()
        if token != "(":
            raise _Partial("expected parameter list")
        self.group(token)
        token = self.token()
        in_type = token in {"->", "where"}
        previous = ""
        while token not in {"{", ";"}:
            if not token or token in _PAIRS.values():
                raise _Partial("incomplete function signature")
            if self.starts_clause(token, previous):
                self.clause(name, token)
                in_type = False
            elif not in_type:
                raise _Partial("unsupported signature syntax")
            elif token in _PAIRS:
                self.group(token)
            previous = token
            token = self.token()
        if token == "{":
            self.group(token)

    def scan(self) -> None:
        depth = 0
        previous = ""
        while token := self.token():
            if previous == "fn" and token.isidentifier():
                self.function(token)
            elif token == "{" and previous == "ghost":
                self.antt()
            elif token in {"(", "["} or (token == "{" and previous == "!"):
                self.group(token)
            elif token == "{":
                depth += 1
                _check_depth(depth)
            elif token == "}" and depth:
                depth -= 1
            elif token in _PAIRS.values() or token in {"requires", "ensures"}:
                raise _Partial("unexpected token outside function signature")
            previous = token
        if depth or previous == "fn":
            raise _Partial("incomplete Rattle source")


def inspect_contracts(path: str | Path) -> ContractReport:
    """Read a single UTF-8 .rt source, without executing tools or following imports."""
    source = Path(path)
    if source.suffix != ".rt":
        return ContractReport(source, "unavailable", reason="expected .rt source")
    try:
        if not S_ISREG(source.stat().st_mode):
            return ContractReport(
                source, "unavailable", reason="no regular source file"
            )
        with source.open("rb") as stream:
            data = stream.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            return ContractReport(source, "partial", reason="source exceeds byte limit")
        scanner = _Scanner(data.decode("utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        return ContractReport(source, "unavailable", reason="source not found")
    except (OSError, ValueError) as error:
        return ContractReport(source, "failed", reason=str(error))
    try:
        scanner.scan()
    except _Partial as error:
        return ContractReport(source, "partial", tuple(scanner.clauses), str(error))
    return ContractReport(
        source, "present" if scanner.clauses else "empty", tuple(scanner.clauses)
    )

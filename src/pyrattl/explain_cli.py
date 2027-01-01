"""Explain saved compiler stderr or a strict proof projection offline."""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import cast, get_args

from ._assumptions import AssumptionEvidence, Build
from .compiler_diagnostics import parse_diagnostics
from .explain_binding import binding_hints
from .explain_bundle import explain_records
from .explain_catalog import Hint, hint
from .explain_compiler import compiler_hint
from .explain_proof import verdict_hint
from .project import CommandResult
from .proof import Freshness, Mode, ProofReport, Verdict

_LIMIT = 1 << 20
_STATUS = "Exit 0 means the explanation succeeded. This does not change the recorded build or proof outcome."
_FIELDS = {
    "verdict",
    "requested_mode",
    "actual_mode",
    "freshness",
    "scope",
    "reason_ids",
}
# Only fixed categories may enter the rules that normally inspect diagnostics.
_REASONS = {
    "evidence.unknown_scope": "Inspected assumptions sidecar has unknown scope",
    "evidence.unpublished": "Independent proof chain unavailable: Producer assumptions sidecar was not published",
    "evidence.uninspected": "Published assumptions sidecar was not inspected",
    "evidence.conditional_mir": "Reviewed guarantee differs from conditional MIR evidence",
    "evidence.missing": "Assumption evidence is missing",
    "evidence.unreadable": "Assumption evidence is unreadable",
    "evidence.outputs": "Ambiguous default outputs",
    "evidence.stale": "Assumption evidence is stale",
    "evidence.unbound": "Assumption evidence is unbound",
    "evidence.review": "Unknown evidence category",
    "proof.review": "Proof event mismatch:",
    "proof.unresolved": "No independent proof verdict available",
    "proof.incomplete": "Build ended before proof completion",
}


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


def _projection(data: bytes) -> ProofReport:
    fields = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(fields, dict) or fields.keys() != _FIELDS:
        raise ValueError
    reasons = fields["reason_ids"]
    if (
        fields["verdict"] not in get_args(Verdict)
        or fields["requested_mode"] not in get_args(Mode)
        or fields["actual_mode"] not in (None, *get_args(Mode))
        or fields["freshness"] not in get_args(Freshness)
        or fields["scope"] not in ("unknown", "conditional-mir", "main-mir")
        or not isinstance(reasons, list)
        or any(not isinstance(key, str) or key not in _REASONS for key in reasons)
    ):
        raise ValueError

    reason_set = set(reasons)
    verified = fields["verdict"] == "verified"
    scope, freshness = fields["scope"], fields["freshness"]
    # A known scope without inspected assumptions can only come from a
    # reviewed guarantee. Fresh sidecars never establish main-mir.
    if (
        scope != "unknown"
        and freshness != "fresh"
        and (
            freshness != "unbound"
            or not verified
            or fields["requested_mode"] != "proved"
            or fields["actual_mode"] != "proved"
        )
    ):
        raise ValueError
    if scope == "main-mir" and freshness == "fresh":
        raise ValueError
    if "evidence.unknown_scope" in reason_set and (
        scope != "unknown" or freshness != "fresh"
    ):
        raise ValueError
    if "evidence.unpublished" in reason_set and (
        verified or scope != "unknown" or freshness != "unbound"
    ):
        raise ValueError
    if "evidence.uninspected" in reason_set and (
        scope != "unknown" or freshness != "unbound"
    ):
        raise ValueError
    if "evidence.conditional_mir" in reason_set and (
        scope != "conditional-mir" or freshness != "fresh"
    ):
        raise ValueError
    evidence_conflicts = {
        "evidence.stale",
        "evidence.unbound",
        "evidence.missing",
        "evidence.unreadable",
    }
    if freshness == "fresh" and reason_set & evidence_conflicts:
        raise ValueError
    # Supply inert placeholders for report fields absent from the projection.
    # The verdict rule expects the failed-target convention (code 1). This
    # synthetic code is never returned to the caller or used to infer a verdict.
    code = 1 if fields["verdict"] == "failed" else 0
    if "proof.incomplete" in reason_set:
        code = 8
    evidence = None
    if scope == "conditional-mir" and freshness == "fresh":
        evidence = AssumptionEvidence(
            Build("", "", Path()), Path(), "present", scope="conditional-mir"
        )
    return ProofReport(
        command=CommandResult((), Path(), code, b"", b""),
        target="",
        invocation="",
        outputs=(),
        requested_mode=fields["requested_mode"],
        actual_mode=fields["actual_mode"],
        allow_unproved=False,
        upstream_revision=None,
        tool_versions=(),
        inputs_digest=None,
        bin_root=None,
        artifact_digests=(),
        evidence=evidence,
        freshness=freshness,
        verdict=fields["verdict"],
        diagnostics=tuple(_REASONS[key] for key in reasons),
        events=b"",
        configuration_digest=None,
        corroboration_scope=scope
        if scope != "unknown" and freshness == "unbound"
        else None,
    )


def _compiler(data: bytes, root: Path) -> tuple[dict[str, object], list[Hint]]:
    if not root.is_dir():
        raise ValueError
    records = parse_diagnostics(data)
    bundle = explain_records(records, root)
    guidance = []
    for item in cast(list[dict[str, object]], bundle["items"]):
        # Groups can replace the compiler's unknown ID with catalog guidance.
        rule = compiler_hint(records[cast(int, item["index"])])
        if rule.id != item["hint_id"]:
            rule = hint(cast(str, item["hint_id"]))
        guidance.append(rule)
    return bundle, guidance


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, epilog=_STATUS)
    modes = parser.add_subparsers(dest="mode", required=True)
    compiler = modes.add_parser(
        "compiler", allow_abbrev=False, help="read stderr bytes"
    )
    compiler.add_argument("--root", required=True, type=Path)
    proof = modes.add_parser(
        "proof",
        allow_abbrev=False,
        help="read a UTF-8 JSON projection",
        description="Required fields: " + ", ".join(sorted(_FIELDS)),
        epilog="Allowed reason_ids: " + ", ".join(_REASONS),
    )
    for mode in (compiler, proof):
        mode.add_argument(
            "--json", action="store_true", help="emit JSON instead of text"
        )
    args = parser.parse_args(argv)

    try:
        data = sys.stdin.buffer.read(_LIMIT + 1)
        if len(data) > _LIMIT:
            raise ValueError
        result: dict[str, object]
        if args.mode == "compiler":
            result, guidance = _compiler(data, args.root)
        else:
            report = _projection(data)
            guidance = [verdict_hint(report), *binding_hints(report)]
            result = {"version": 1, "verdict": report.verdict}
    except (ValueError, OSError, RecursionError):
        print("Invalid input or root. Input must be at most 1 MiB.", file=sys.stderr)
        return 2

    if args.json:
        result.update(status=_STATUS, hints=[asdict(rule) for rule in guidance])
        print(json.dumps(result))
    else:
        print(_STATUS)
        for rule in guidance:
            print(f"[{rule.id}] {rule.summary} {rule.next_step} {rule.doc_anchor}")
        if result.get("truncated"):
            print("Additional diagnostics omitted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

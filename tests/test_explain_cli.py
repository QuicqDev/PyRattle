import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pyrattl.compiler_diagnostics import parse_diagnostics
from pyrattl.explain_bundle import explain_records
from pyrattl.explain_cli import _projection, main
from pyrattl.explain_compiler import compiler_hint
from pyrattl.explain_proof import verdict_hint

_PROJECTION = {
    "verdict": "failed",
    "requested_mode": "proved",
    "actual_mode": None,
    "freshness": "unbound",
    "scope": "unknown",
    "reason_ids": ["evidence.missing"],
}


def _invoke(data: bytes, *args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with (
        patch("sys.stdin", io.TextIOWrapper(io.BytesIO(data))),
        patch("subprocess.Popen", side_effect=AssertionError("unexpected tool")),
        redirect_stdout(out),
        redirect_stderr(err),
    ):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


class ExplainCliTests(unittest.TestCase):
    def test_module_failed_build_is_successfully_explained(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "pyrattl.explain_cli", "proof", "--json"],
            input=json.dumps(_PROJECTION).encode(),
            capture_output=True,
            check=False,
        )
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        output = json.loads(result.stdout)
        self.assertIn("explanation succeeded", output["status"])
        self.assertEqual(output["verdict"], "failed")
        self.assertEqual(
            [rule["id"] for rule in output["hints"]],
            ["proof.failed", "evidence.unbound", "evidence.missing"],
        )

    def test_verified_scopes(self) -> None:
        for scope, freshness, reasons, expected in (
            ("main-mir", "unbound", [], ["evidence.unbound"]),
            ("unknown", "fresh", [], ["evidence.unknown_scope"]),
            (
                "conditional-mir",
                "fresh",
                ["evidence.conditional_mir"],
                ["evidence.conditional_mir"],
            ),
            (
                "unknown",
                "unbound",
                ["evidence.uninspected"],
                ["evidence.unbound", "evidence.uninspected"],
            ),
        ):
            with self.subTest(scope=scope, freshness=freshness):
                data = json.dumps(
                    dict(
                        _PROJECTION,
                        verdict="verified",
                        actual_mode="proved",
                        scope=scope,
                        freshness=freshness,
                        reason_ids=reasons,
                    )
                ).encode()
                self.assertEqual(_projection(data).scope, scope)
                code, text, err = _invoke(data, "proof", "--json")
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(
                    [h["id"] for h in json.loads(text)["hints"]],
                    ["proof.verified", *expected],
                )

    def test_proof_text_uses_shared_rules(self) -> None:
        projection = dict(
            _PROJECTION,
            verdict="indeterminate",
            actual_mode="proved",
            freshness="fresh",
            scope="conditional-mir",
            reason_ids=[],
        )
        code, text, err = _invoke(json.dumps(projection).encode(), "proof")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("proof.unresolved", text)
        self.assertIn("evidence.conditional_mir", text)
        self.assertIn("native executable", text)
        projection.update(
            verdict="verified",
            actual_mode="unproved",
            freshness="stale",
            scope="unknown",
        )
        code, text, err = _invoke(json.dumps(projection).encode(), "proof")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("proof.review", text)
        self.assertIn("evidence.stale", text)
        self.assertNotIn("proof.verified", text)

    def test_interrupted_projection_uses_incomplete_hint(self) -> None:
        projection = dict(
            _PROJECTION,
            verdict="indeterminate",
            actual_mode="proved",
            freshness="unbound",
            scope="unknown",
            reason_ids=["proof.incomplete"],
        )
        code, text, err = _invoke(json.dumps(projection).encode(), "proof", "--json")
        self.assertEqual((code, err), (0, ""))
        output = json.loads(text)
        self.assertEqual(
            [rule["id"] for rule in output["hints"][:1]], ["proof.incomplete"]
        )
        self.assertEqual(
            output["hints"][0]["id"],
            verdict_hint(_projection(json.dumps(projection).encode())).id,
        )

    def test_contradictory_evidence_projection_is_rejected(self) -> None:
        for projection in (
            dict(
                _PROJECTION,
                verdict="verified",
                actual_mode="proved",
                scope="main-mir",
                freshness="fresh",
                reason_ids=[],
            ),
            dict(
                _PROJECTION,
                verdict="verified",
                actual_mode="proved",
                scope="conditional-mir",
                freshness="stale",
                reason_ids=[],
            ),
            dict(_PROJECTION, freshness="fresh", reason_ids=["evidence.stale"]),
            dict(_PROJECTION, freshness="fresh", reason_ids=["evidence.unbound"]),
            dict(_PROJECTION, freshness="fresh", reason_ids=["evidence.missing"]),
            dict(_PROJECTION, freshness="fresh", reason_ids=["evidence.unreadable"]),
            dict(
                _PROJECTION,
                freshness="unbound",
                scope="conditional-mir",
                reason_ids=[],
            ),
        ):
            with self.subTest(projection=projection):
                code, text, err = _invoke(
                    json.dumps(projection).encode(), "proof", "--json"
                )
                self.assertEqual((code, text), (2, ""))
                self.assertNotIn("private", err)

    def test_compiler_safe_bundle_and_text(self) -> None:
        data = (
            b"error: expected a name\n --> main.rt:1:2\n"
            b"note: SECRET\xff\nerror: expected one source file\n --> ../SECRET:3:1\n"
        )
        with TemporaryDirectory() as directory:
            root = Path(directory) / "SECRET"
            root.mkdir()
            (root / "main.rt").touch()
            args = ("compiler", "--root", str(root))
            code, text, err = _invoke(data, *args, "--json")
            self.assertEqual((code, err), (0, ""))
            self.assertNotIn("SECRET", text)
            output = json.loads(text)
            records = parse_diagnostics(data)
            for key, value in explain_records(records, root).items():
                self.assertEqual(output[key], value)
            self.assertEqual(output["hints"][0], asdict(compiler_hint(records[0])))
            code, text, err = _invoke(data, *args)
            self.assertEqual((code, err), (0, ""))
            self.assertIn(compiler_hint(records[2]).next_step, text)
            self.assertNotIn("SECRET", text)
            self.assertNotIn("expected a name", text)

    def test_compiler_limits_guidance_to_retained_records(self) -> None:
        data = b"error: SECRET\n" * 100 + b"error: expected a name\n"
        code, text, err = _invoke(data, "compiler", "--root", ".", "--json")
        self.assertEqual((code, err), (0, ""))
        output = json.loads(text)
        self.assertTrue(output["truncated"])
        self.assertEqual(len(output["hints"]), 100)
        self.assertEqual(
            [rule["id"] for rule in output["hints"]],
            [item["hint_id"] for item in output["items"]],
        )
        self.assertNotIn("syntax.name", text)
        self.assertNotIn("SECRET", text)

    def test_bad_projection(self) -> None:
        valid = json.dumps(_PROJECTION).encode()
        cases = [
            b"",
            b"[]",
            b"{}",
            b"\xff",
            valid + b"{}",
            b'{"verdict":"verified",' + valid[1:],
            b"[" * 2000 + b"]" * 2000,
        ]
        for key, value in [
            ("verdict", "SECRET"),
            ("requested_mode", None),
            ("actual_mode", False),
            ("freshness", "present"),
            ("scope", "native"),
            ("reason_ids", {}),
            ("reason_ids", ["evidence.missing", "SECRET"]),
            ("reason_ids", [None]),
            ("reason_ids", [float("nan")]),
            ("assumptions", "SECRET"),
        ]:
            cases.append(json.dumps({**_PROJECTION, key: value}).encode())
        for data in cases:
            with self.subTest(data=data[:150]):
                code, text, err = _invoke(data, "proof", "--json")
                self.assertEqual((code, text), (2, ""))
                self.assertNotIn("SECRET", err)
                self.assertNotIn("Traceback", err)

    def test_byte_limit_before_output(self) -> None:
        for args, prefix in [
            (("proof",), json.dumps(_PROJECTION).encode()),
            (("compiler", "--root", ".", "--json"), b"error: expected a name\n"),
        ]:
            data = prefix.ljust(1 << 20)
            self.assertEqual(_invoke(data, *args)[0], 0)
            self.assertEqual(_invoke(data + b" ", *args)[:2], (2, ""))

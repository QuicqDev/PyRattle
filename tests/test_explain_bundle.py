import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl.compiler_diagnostics import Diagnostic, parse_diagnostics
from pyrattl.explain_bundle import explain_records


class ExplainBundleTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "SECRET-project"
        self.root.mkdir()
        (self.root / "main.rt").touch()

    def test_unsafe_position_preserves_indices_and_repeated_lines(self) -> None:
        (self.root.parent / "SECRET.rt").touch()
        records = parse_diagnostics(
            b"error: expected a name\n --> ../SECRET.rt:7:1\n"
            b"note: the move is at main.rt:7:2\n"
            b"note: SECRET\xff\n"
            b"error: expected a name\n --> main.rt:7:3\n"
            b"note: the move is at main.rt:7:2\n"
            b"error: expected one source file\n"
        )
        bundle = explain_records(iter(records), self.root)
        encoded = json.dumps(bundle)
        self.assertNotIn("SECRET", encoded)
        note = {"path": "main.rt", "line": 7, "column": 2}
        self.assertEqual(
            json.loads(encoded),
            {
                "version": 1,
                "items": [
                    {"index": 0, "hint_id": "syntax.name", "related": [1, 2]},
                    {"index": 1, "hint_id": "unknown", "related": [], "location": note},
                    {"index": 2, "hint_id": "unknown", "related": []},
                    {
                        "index": 3,
                        "hint_id": "syntax.name",
                        "related": [4],
                        "location": {"path": "main.rt", "line": 7, "column": 3},
                    },
                    {"index": 4, "hint_id": "unknown", "related": [], "location": note},
                    {"index": 5, "hint_id": "invocation.source_count", "related": []},
                ],
                "truncated": False,
            },
        )

    def test_unsafe_position_uses_only_exported_coordinates(self) -> None:
        record = Diagnostic(b"SECRET", "SECRET", "error", "main.rt", -1, 2, "E123")
        self.assertEqual(
            explain_records([record], str(self.root))["items"],
            [
                {
                    "index": 0,
                    "hint_id": "compiler.unknown",
                    "related": [],
                    "location": {"path": "main.rt", "column": 2},
                }
            ],
        )

    def test_limit_cuts_note_chain_without_dangling_indices(self) -> None:
        records = parse_diagnostics(b"error: moved\n" + b"note: context\n" * 100)
        exact = explain_records(records[:100], self.root)
        self.assertFalse(exact["truncated"])
        overflow = explain_records(iter(records), self.root)
        self.assertEqual(overflow, {**exact, "truncated": True})
        items = json.loads(json.dumps(overflow))["items"]
        self.assertEqual([item["index"] for item in items], list(range(100)))
        self.assertEqual(items[0]["related"], list(range(1, 100)))
        self.assertEqual(items[0]["hint_id"], "compiler.unknown")

    def test_empty(self) -> None:
        self.assertEqual(
            explain_records([], self.root),
            {"version": 1, "items": [], "truncated": False},
        )

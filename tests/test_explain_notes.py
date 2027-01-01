import unittest
from unittest.mock import patch

from pyrattl.compiler_diagnostics import Diagnostic, parse_diagnostics
from pyrattl.explain_catalog import hint
from pyrattl.explain_notes import Group, group_notes


class ExplainNotesTests(unittest.TestCase):
    def test_repeated_errors_and_notes_keep_distinct_indices(self) -> None:
        block = (
            b"error: moved\n --> private.rt:4:2\n"
            b"note: in the macro call at macro.rt:1:3\n"
            b"note: the borrow is at ../private.rt:5:2\n"
            b"note: the move is at private.rt:3:1\n"
            b"note: the move is at private.rt:3:1\n"
            b"note: the value is at private.rt:2:1\n"
        )
        records = parse_diagnostics(block * 2)
        with (
            patch("builtins.open", side_effect=AssertionError),
            patch("io.open", side_effect=AssertionError),
        ):
            groups = group_notes(iter(records))
        self.assertEqual(
            groups,
            (
                Group(0, (1, 2, 3, 4, 5), "compiler.unknown"),
                Group(6, (7, 8, 9, 10, 11), "compiler.unknown"),
            ),
        )
        self.assertEqual(hint(groups[0].hint_id).id, groups[0].hint_id)

    def test_orphan_note_and_unknown_severity_break_association(self) -> None:
        before = parse_diagnostics(
            b"note: the borrow is at a.rt:2:3\nnote: orphan\n"
            b"error: moved\nnote: the move is at a.rt:1:2\n"
        )
        after = parse_diagnostics(
            b"note: the value is at a.rt:3:4\nnote: orphan\n"
            b"error: moved\nnote: context\n"
        )
        for boundary in (
            *parse_diagnostics(b"unclassified output\n"),
            Diagnostic(b"warning: context\n", "context", "warning"),
        ):
            with self.subTest(severity=boundary.severity):
                groups = group_notes((*before, boundary, *after))
                self.assertEqual(
                    [(g.primary_index, g.related_indices) for g in groups],
                    [(0, ()), (1, ()), (2, (3,)), (4, ()), (5, ()), (6, ()), (7, (8,))],
                )

    def test_empty_and_consecutive_errors(self) -> None:
        self.assertEqual(group_notes(()), ())
        records = parse_diagnostics(b"error: moved\nerror: moved\n")
        self.assertEqual(
            group_notes(records),
            (Group(0, (), "compiler.unknown"), Group(1, (), "compiler.unknown")),
        )

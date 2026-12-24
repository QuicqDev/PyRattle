import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pyrattl.compiler_diagnostics import Diagnostic, parse_diagnostics
from pyrattl.locations import export_locations
from pyrattl.project import CommandResult, Project


class LocationTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "SECRET-workspace"
        self.source = self.root / "src/main.rt"
        self.source.parent.mkdir(parents=True)
        self.source.write_text("fn main()\n    # SECRET\n")

    def test_relative_and_absolute_paths(self) -> None:
        for path in ("src/main.rt", str(self.source)):
            with self.subTest(path=path):
                record = Diagnostic(b"SECRET", "SECRET", "error", path, 1, 10, "E001")
                self.assertEqual(
                    json.loads(export_locations([record], root=self.root)),
                    {
                        "version": 1,
                        "diagnostics": [
                            {
                                "severity": "error",
                                "code": "E001",
                                "path": "src/main.rt",
                                "line": 1,
                                "column": 10,
                            }
                        ],
                    },
                )

    def test_missing_fields_and_invalid_bytes(self) -> None:
        records = parse_diagnostics(
            b"SECRET\xff\nerror: SECRET\n --> src/\xff.rt:3:4\nnote: SECRET"
        )
        payload = export_locations(
            [*records, Diagnostic(b"", "", "SECRET", "src/main.rt", 2, code="SECRET")],
            root=self.root,
        )
        self.assertEqual(
            json.loads(payload)["diagnostics"],
            [
                {"severity": None, "code": None},
                {"severity": "error", "code": None},
                {"severity": "note", "code": None},
                {"severity": None, "code": None, "path": "src/main.rt", "line": 2},
            ],
        )
        self.assertEqual(
            json.loads(export_locations([], root=self.root)),
            {"version": 1, "diagnostics": []},
        )

    def test_unsafe_paths_omit_entire_location(self) -> None:
        outside = self.root.parent / "SECRET.rt"
        outside.touch()
        for path in (
            str(outside),
            "../SECRET.rt",
            r"C:\SECRET.rt",
            "SECRET\x00.rt",
            "missing-SECRET.rt",
            "src",
        ):
            with self.subTest(path=path):
                self.assert_no_location(path)

    def test_symlink_escape(self) -> None:
        outside = self.root.parent / "SECRET.rt"
        outside.touch()
        try:
            (self.root / "link.rt").symlink_to(outside)
        except OSError as error:
            self.skipTest(str(error))
        self.assert_no_location("link.rt")

    def assert_no_location(self, path: str) -> None:
        record = Diagnostic(b"", "", "note", path, 1, 2)
        self.assertEqual(
            json.loads(export_locations([record], root=self.root)),
            {"version": 1, "diagnostics": [{"severity": "note", "code": None}]},
        )

    def test_project_streams_remain_private(self) -> None:
        project = Project(self.root)
        stderr = b"error: expected ':' SECRET\xff\n --> src/main.rt:1:10\n1 | SECRET"

        def invoke(*args: str) -> CommandResult:
            events = Path(args[3].split("=", 1)[1])
            events.write_bytes(b'{"progress":{"stderr":"SECRET"}}\n')
            return CommandResult(args, self.root, 1, b"SECRET", stderr)

        with patch.object(project, "invoke", side_effect=invoke):
            for run in (project.build, project.test, project.check):
                with self.subTest(run=run.__name__):
                    result = run("//:program")
                    payload = export_locations(
                        parse_diagnostics(result.command.stderr), root=project.root
                    )
                    self.assertNotIn("SECRET", payload)
                    self.assertEqual(
                        json.loads(payload)["diagnostics"],
                        [
                            {
                                "severity": "error",
                                "code": None,
                                "path": "src/main.rt",
                                "line": 1,
                                "column": 10,
                            }
                        ],
                    )
                    self.assertEqual(result.command.stderr, stderr)

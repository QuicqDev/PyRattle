"""Process-level fixtures for the pinned external rattle_binary workflow."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl.build import BuildResult, build
from pyrattl.project import Project

_FAKE = """
import os, sys, time
from pathlib import Path
build, invocation, output, target = sys.argv[1:]
assert build == "build" and invocation.startswith("--invocation_id=")
assert output.startswith("--build_event_json_file=")
path = Path(output.split("=", 1)[1])
assert path.is_absolute() and not path.exists()
assert path.parent.stat().st_mode & 0o077 == 0
Path("location").write_text(str(path))
mode = Path("mode").read_text()
if mode not in ("missing", "failed-missing"):
    data = Path("fixture").read_bytes()
    path.write_bytes(data.replace(b"UUID", invocation.split("=", 1)[1].encode()))
if mode == "malformed":
    path.write_bytes(b"{")
if mode == "interrupt":
    time.sleep(10)
os.write(1, b"out")
os.write(2, b"\\xff")
sys.exit(2 if mode in ("failure", "failed-missing") else 0)
"""


@unittest.skipUnless(os.name == "posix", "POSIX executable fixtures")
class BuildTests(unittest.TestCase):
    def setUp(self) -> None:
        workspace = TemporaryDirectory(prefix="build test ")
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.tool = self.root / "bazel"
        self.tool.write_text(f"#!{sys.executable}\n" + _FAKE)
        self.tool.chmod(0o700)
        self.project = Project(self.root, bazel=self.tool)
        self.binary = self.root / "bazel-out/k8-fastbuild/bin/program"
        self.binary.parent.mkdir(parents=True)
        self.binary.write_bytes(b"#!/bin/sh\necho ready\n")
        self.binary.chmod(0o755)
        self.file: dict[str, object] = {
            "uri": self.binary.as_uri(),
            "length": str(self.binary.stat().st_size),
            "digest": hashlib.sha256(self.binary.read_bytes()).hexdigest(),
        }
        self.group: dict[str, object] = {"name": "default", "fileSets": [{"id": "1"}]}
        self.identity: dict[str, object] = {
            "label": "//:program",
            "configuration": {"id": "cfg"},
        }
        self.completed: dict[str, object] = {
            "success": True,
            "outputGroup": [self.group],
        }
        self.events: list[dict[str, object]] = [
            {"id": {"started": {}}, "started": {"uuid": "UUID", "command": "build"}},
            {
                "id": {"namedSet": {"id": "0"}},
                "namedSetOfFiles": {"files": [self.file]},
            },
            {
                "id": {"namedSet": {"id": "1"}},
                "namedSetOfFiles": {"fileSets": [{"id": "0"}]},
            },
            {"id": {"targetCompleted": self.identity}, "completed": self.completed},
            {
                "id": {"buildFinished": {}},
                "finished": {"exitCode": {"name": "SUCCESS"}},
                "lastMessage": True,
            },
        ]

    def invoke(self, mode: str = "success", target: str = "//:program") -> BuildResult:
        (self.root / "mode").write_text(mode)
        (self.root / "fixture").write_text(
            "".join(json.dumps(e) + "\n" for e in self.events)
        )
        cwd = Path.cwd()
        result = build(self.project, target)
        self.assertEqual(Path.cwd(), cwd)
        self.assertEqual(result.command.cwd, self.root)
        self.assertEqual(result.command.stdout, b"out")
        self.assertEqual(result.command.stderr, b"\xff")
        self.assertFalse(Path((self.root / "location").read_text()).parent.exists())
        return result

    def reject(self, mode: str = "success") -> BuildResult:
        result = self.invoke(mode)
        self.assertIsNone(result.program)
        self.assertIsNone(result.executable)
        self.assertTrue(result.diagnostics)
        return result

    def test_program_and_fresh_evidence(self) -> None:
        result = self.invoke()
        self.assertEqual(result.outputs, (self.binary,))
        self.assertEqual(result.executable, self.binary)
        self.assertEqual(result.diagnostics, ())
        self.assertIn(result.invocation.encode(), result.events)
        assert result.program is not None
        self.assertEqual(result.program.run().stdout, "ready\n")
        self.events[0]["started"] = {"uuid": result.invocation, "command": "build"}
        other = self.reject()
        self.assertNotEqual(result.invocation, other.invocation)
        self.assertNotEqual(result.command.argv[3], other.command.argv[3])

    def test_package_inline_with_sidecar(self) -> None:
        binary = self.binary.parent / "pkg/program"
        binary.parent.mkdir()
        self.binary.rename(binary)
        self.file["uri"] = binary.as_uri()
        sidecar = binary.with_suffix(".verdict.axioms")
        sidecar.write_bytes(b"list")
        sidecar.chmod(0o555)
        self.identity["label"] = "//pkg:program"
        del self.group["fileSets"]
        self.group["inlineFiles"] = [{"uri": sidecar.as_uri()}, self.file]
        result = self.invoke(target="//pkg:program")
        self.assertEqual(result.executable, binary)
        self.assertEqual(result.outputs, (sidecar, binary))
        self.assertEqual(sidecar.read_bytes(), b"list")

    def test_malformed_or_failed_finish(self) -> None:
        self.assertEqual(self.reject("malformed").events, b"{")
        self.events[-1]["finished"] = {"exitCode": {"name": "BUILD_FAILURE", "code": 1}}
        self.assertEqual(self.reject().command.returncode, 0)

    def test_second_workspace_has_no_fallback_to_first(self) -> None:
        first = self.invoke()
        with TemporaryDirectory() as directory:
            second = Path(directory).resolve()
            (second / "mode").write_text("missing")
            result = build(Project(second, bazel=self.tool), "//:program")
            self.assertEqual(result.command.cwd, second)
            self.assertIsNone(result.program)
            self.assertNotEqual(first.invocation, result.invocation)
        self.assertEqual(self.invoke().executable, self.binary)

    def test_bad_evidence(self) -> None:
        valid = self.events
        for events in (
            valid[:-1],
            valid[1:],
            valid[:4] + valid[3:],
            valid[:2] + valid[1:],
            [*valid, {}],
            [{}],
            valid[:1] + valid[2:],
        ):
            with self.subTest(events=events):
                self.events = events
                self.reject()
        self.events = valid
        self.completed["success"] = False
        self.reject()
        self.completed["success"] = True
        self.identity["label"] = "//:other"
        self.reject()
        self.identity["label"] = "//:program"
        self.identity["aspect"] = "aspect"
        self.reject()

    def test_incomplete_cyclic_remote_or_ambiguous(self) -> None:
        self.group["incomplete"] = True
        self.reject()
        del self.group["incomplete"]
        self.events[2]["namedSetOfFiles"] = {"fileSets": [{"id": "1"}]}
        self.reject()
        other = self.binary.with_name("another")
        other.write_bytes(b"other")
        other.chmod(0o755)
        for uri in (
            "bytestream://remote/program",
            other.as_uri(),
            self.binary.as_uri(),
        ):
            self.events[2]["namedSetOfFiles"] = {"files": [self.file, {"uri": uri}]}
            self.reject()

    def test_invalid_output(self) -> None:
        self.binary.chmod(0o644)
        self.reject()
        self.binary.chmod(0o755)
        data = self.binary.read_bytes()
        self.binary.write_bytes(b"x" * len(data))
        self.reject()
        self.binary.write_bytes(data)
        alias = self.root / "input"
        alias.hardlink_to(self.binary)
        self.reject()
        self.binary.unlink()
        self.reject()
        self.binary.symlink_to(alias)
        self.reject()
        self.assertEqual(alias.read_bytes(), data)

    def test_missing_events_without_stderr(self) -> None:
        for code in (0, 2):
            self.tool.write_text(f"#!{sys.executable}\nraise SystemExit({code})\n")
            result = build(self.project, "//:program")
            self.assertEqual(result.command.stderr, b"")
            self.assertEqual(
                result.diagnostics,
                (f"Bazel exited with status {code} without writing build events.",),
            )

    def test_no_fallback_or_side_effects(self) -> None:
        (self.root / "bazel-bin").symlink_to(self.binary.parent)
        paths = [self.binary, self.tool]
        for suffix in (".axioms", ".1.partial", ".verdict.axioms"):
            path = self.binary.with_suffix(suffix)
            path.write_bytes(b"existing")
            paths.append(path)
        before = [p.read_bytes() for p in paths]
        for mode, status in (("missing", 0), ("failed-missing", 2)):
            missing = self.reject(mode)
            self.assertEqual(missing.events, b"")
            self.assertEqual(
                missing.diagnostics,
                (
                    f"Bazel exited with status {status} without writing build events. See command.stderr.",
                ),
            )
        failed = self.reject("failure")
        self.assertEqual(failed.command.returncode, 2)
        self.assertTrue(failed.events)
        self.project = Project(self.root, bazel=self.tool, timeout=0.5)
        (self.root / "location").unlink()
        with self.assertRaises(subprocess.TimeoutExpired):
            self.invoke("interrupt")
        self.assertFalse(Path((self.root / "location").read_text()).parent.exists())
        self.assertEqual([p.read_bytes() for p in paths], before)

    def test_invalid_label_never_invokes(self) -> None:
        with self.assertRaises(ValueError):
            build(self.project, "--nobuild")
        self.assertFalse((self.root / "location").exists())

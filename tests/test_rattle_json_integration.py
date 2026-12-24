"""Build the pinned upstream cat and exercise the JSON bridge. See docs/integration.md."""

import json
import os
import platform
import sys
import tempfile
import unittest
from pathlib import Path

import pyrattl
from pyrattl.compiler import CompileError, compile_binary
from pyrattl.project import Project

# anthropics/rattle 3237c1496bb7566637d2bacf51c67d8c984d4e56
CAT = Path("tests/programs/cat/src/main.rt")
CAT_SHA256 = "6d8de8c49470646e419b97392814361eb6874413eb5c591c20fed656494097d1"
CRATES = ("core", "os", "access", "heap", "global", "alloc", "std")


class RattleJsonIntegrationTests(unittest.TestCase):
    @unittest.skipUnless(
        sys.platform == "linux" and platform.machine() == "x86_64",
        "Rattle cat requires x86-64 Linux",
    )
    def test_build_and_run_json(self) -> None:
        workspace = os.environ.get("PYRATTLE_TEST_ROOT")
        if not workspace:
            self.skipTest(
                "set PYRATTLE_TEST_ROOT to a trusted Rattle workspace (unproved build)"
            )

        root = Path(workspace)
        self.assertTrue(root.is_absolute(), "PYRATTLE_TEST_ROOT must be absolute")
        compiler = root / "build/rattle"
        if not compiler.is_file() or not os.access(compiler, os.X_OK):
            self.skipTest(f"missing or non-executable Rattle compiler: {compiler}")

        prepared = Path(
            os.environ.get("PYRATTLE_TEST_LIBRARIES", root / "bazel-bin/library")
        )
        self.assertTrue(
            prepared.is_absolute(), "PYRATTLE_TEST_LIBRARIES must be absolute"
        )
        libraries = {name: prepared / name / f"{name}.rti" for name in CRATES}
        for interface in libraries.values():
            for suffix in (".rti", ".rtc", ".rts", ".rtg"):
                path = interface.with_suffix(suffix)
                if not path.is_file():
                    self.skipTest(f"missing prepared Rattle library file: {path}")

        project = Project(root, rattle=compiler, timeout=300)
        with tempfile.TemporaryDirectory() as directory:
            try:
                result = compile_binary(
                    project,
                    CAT,
                    output=Path(directory) / "cat",
                    crate_name="cat",
                    libraries=libraries,
                    dependencies=("core", "std"),
                    allow_unproved=True,
                    expected_sha256={CAT: CAT_SHA256},
                )
            except CompileError as exc:
                self.fail(f"{exc}: {exc.command.stderr.decode(errors='replace')}")

            payload = {"items": ["雪", None, True, 7], "message": "one\ntwo"}
            raw = b"raw-bytes\x00\xff\n"
            bytes_result = pyrattl.run_bytes(result.output, input=raw, timeout=5)
            self.assertEqual(bytes_result.returncode, 0)
            self.assertEqual(bytes_result.stderr, b"")
            self.assertEqual(bytes_result.stdout, raw)
            reply = pyrattl.run_json(result.output, payload, timeout=5, stderr_limit=0)
            # Python equality alone would accept 1 in place of true.
            self.assertEqual(
                json.dumps(reply, sort_keys=True), json.dumps(payload, sort_keys=True)
            )

"""Check the JSON bridge's reviewed Bzlmod pin without running Bazel."""

import argparse
import ast
import base64
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "examples/json_bridge/MODULE.bazel"
FIXTURE = ROOT / "tests/fixtures/bazel_module.json"


PATCH_COMMANDS = [
    "ln -s rattle/MODULE.bazel MODULE.bazel",
    "cp rattle/BUILD.bazel BUILD.bazel",
    "ln -s rattle/library library",
    "ln -s rattle/bazel bazel",
    "ln -s rattle/compiler compiler",
    "ln -s rattle/logic logic",
    "cp rattle/antt/BUILD.bazel antt/BUILD.bazel",
]
MODEL = "compiler/backend/refinement/model/source"


class BazelModuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pin = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.actual = MODULE.read_text(encoding="utf-8")

    def test_module(self) -> None:
        pin = self.pin
        self.assertEqual(pin["repository"], "https://github.com/anthropics/rattle")
        self.assertEqual(pin["revision"], "3237c1496bb7566637d2bacf51c67d8c984d4e56")
        self.assertEqual(pin["version"], "0.0.0-" + pin["revision"])
        self.assertEqual(pin["bazel_compatibility"], [">=9.3.1", "<10.0.0"])

        digest = pin["archive_sha256"]
        self.assertEqual(
            digest, "4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0"
        )
        integrity = "sha256-" + base64.b64encode(bytes.fromhex(digest)).decode("ascii")
        expected = f"""
module(
    name = "json_bridge",
    bazel_compatibility = {pin["bazel_compatibility"]!r},
)
bazel_dep(name = "rattle", version = {pin["version"]!r})
archive_override(
    module_name = "rattle",
    urls = ["{pin["repository"]}/archive/{pin["revision"]}.tar.gz"],
    integrity = {integrity!r},
    strip_prefix = "rattle-{pin["revision"]}",
    patch_cmds = {PATCH_COMMANDS!r},
)
"""
        self.assertEqual(
            ast.dump(ast.parse(self.actual)), ast.dump(ast.parse(expected))
        )

    def test_offline_archive_keeps_rattle_and_antt_trees(self) -> None:
        """Exercise the checked-in prefix against an archive-shaped fixture."""
        revision = self.pin["revision"]
        wrapper = f"rattle-{revision}"
        files = (
            "rattle/MODULE.bazel",
            "rattle/BUILD.bazel",
            "rattle/library/core/BUILD.bazel",
            "rattle/library/std/BUILD.bazel",
            "rattle/bazel/rules.bzl",
            "rattle/logic/linux/table/model.bzl",
            f"rattle/{MODEL}/BUILD.bazel",
            f"rattle/{MODEL}/model.lock",
            f"rattle/{MODEL}/x86/antt-project.json",
            f"rattle/{MODEL}/x86-user/antt-project.json",
            "x86-model/x86/antt/antt-project.json",
            "x86-model/x86-user/antt/antt-project.json",
            "rattle/antt/BUILD.bazel",
            "rattle/bazel/antt_src.bzl",
            "rattle/compiler/backend/refinement/model/source/x86_model.bzl",
            "rattle/logic/linux/table/call_table.bzl",
            "rattle/library/json_bridge/src/reader.rt",
            "antt/Cargo.toml",
            "antt/lib/antt-project.json",
            "third_party/rustfmt/tools/format/src/rules.rt",
            "antt/third_party/smalltt/bench/cross/conv_eval.prelude.core.antt",
        )
        links = {
            "rattle/tools/format/src/rules.rt": "../../../../third_party/rustfmt/tools/format/src/rules.rt",
            "antt/bench/cross/conv_eval.prelude.core.antt": "../../third_party/smalltt/bench/cross/conv_eval.prelude.core.antt",
        }

        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w:gz") as tar:
            for name in files:
                info = tarfile.TarInfo(f"{wrapper}/{name}")
                data = (
                    b'name = "bootstrapped"'
                    if name == "rattle/BUILD.bazel"
                    else name.encode()
                )
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            for name, target in links.items():
                info = tarfile.TarInfo(f"{wrapper}/{name}")
                info.type = tarfile.SYMTYPE
                info.linkname = target
                tar.addfile(info)

        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            prefix = f"{wrapper}/"
            with tarfile.open(
                fileobj=io.BytesIO(archive.getvalue()), mode="r:gz"
            ) as tar:
                for member in tar.getmembers():
                    self.assertTrue(member.name.startswith(prefix))
                    member.name = member.name[len(prefix) :]
                    tar.extract(member, destination, filter="data")

            for command in PATCH_COMMANDS:
                subprocess.run(command.split(), cwd=destination, check=True)
            for name in files:
                self.assertTrue((destination / name).is_file(), name)
                if name.startswith("rattle/"):
                    exposed = destination / name.removeprefix("rattle/")
                    self.assertTrue(exposed.is_file(), name)
                    self.assertEqual(
                        exposed.read_bytes(), (destination / name).read_bytes()
                    )
            self.assertIn(
                'name = "bootstrapped"', (destination / "BUILD.bazel").read_text()
            )
            # model.bzl looks beside the real module directory.
            model = (destination / "MODULE.bazel").resolve(
                strict=True
            ).parent.parent / "x86-model"
            for folder in ("x86", "x86-user"):
                self.assertTrue((model / folder / "antt/antt-project.json").is_file())
            for name in links:
                self.assertTrue((destination / name).is_symlink())
            for path in destination.rglob("*"):
                if path.is_symlink():
                    self.assertTrue(path.exists(), f"dangling symlink: {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", choices=["module", "archive"], default="module")
    parser.parse_args()
    unittest.main(argv=[__file__])

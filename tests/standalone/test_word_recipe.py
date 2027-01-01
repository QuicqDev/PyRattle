"""Offline producer plans using synthetic files only."""

import hashlib
import shutil
import sys
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

# The producer lives outside the bridge wheel, including under -I discovery.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from standalone.build.manifest import Library, PayloadFile, PayloadV1
    from standalone.build.word_recipe import WordLock, recipe, verify_outputs
finally:
    sys.path.pop(0)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


BUILD = "examples/word_count/BUILD.bazel"
OUTPUT = "bazel-bin/examples/word_count/word_count"
RULE = b"""load("//bazel:rules.bzl", "rattle_binary")
rattle_binary(
    name = "word_count",
    deps = ["//library/std"],
)
"""


class WordRecipeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "staged workspace"
        revision = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
        image = digest(b"fake image")
        self.inputs = {
            "REVISION": (revision + "\n").encode(),
            "IMAGE": f"sha256:{image}\n".encode(),
            "SOURCE_DATE_EPOCH": b"1700000000\n",
            BUILD: RULE,
            "MODULE.bazel": b'module(name="fixture")',
            "bazel/BUILD.bazel": b'label_flag(name="rattle",build_setting_default="//tools:rattlec",visibility=["//visibility:public"])',
            "bazel/rules.bzl": b"""def rattle_binary(name, deps):
    native.genrule(
        name = name + "_gen",
        srcs = ["src/main.rt"] + deps,
        tools = ["//bazel:rattle"],
        outs = [name],
        cmd = "$(location //bazel:rattle) $(SRCS) > $@",
    )
""",
            "tools/BUILD.bazel": b'exports_files(["rattlec"])',
            "library/std/BUILD.bazel": b'filegroup(name="std",srcs=["std.rti"],visibility=["//visibility:public"])',
            "examples/word_count/src/main.rt": b"fake source",
            "tools/bazel": b"fake bazel",
            "tools/rattlec": b"fake compiler",
            "MODULE.bazel.lock": b"module pins",
            "Cargo.lock": b"cargo pins",
            "library/std/std.rti": b"std",
            "library/core/core.rti": b"core",
        }
        for name, data in self.inputs.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.lock = WordLock(
            revision=revision,
            image_sha256=image,
            epoch=1700000000,
            bazel_sha256=digest(b"fake bazel"),
            compiler_sha256=digest(b"fake compiler"),
            build_sha256=digest(RULE),
            main_sha256=digest(b"fake source"),
            module_lock_sha256=digest(b"module pins"),
            cargo_lock_sha256=digest(b"cargo pins"),
            workspace=tuple(
                Library(name, digest(self.inputs[name]))
                for name in (
                    "MODULE.bazel",
                    "bazel/BUILD.bazel",
                    "bazel/rules.bzl",
                    "tools/BUILD.bazel",
                )
            ),
            libraries=(
                Library(
                    "library/std/BUILD.bazel",
                    digest(self.inputs["library/std/BUILD.bazel"]),
                ),
                Library("library/std/std.rti", digest(b"std")),
                Library("library/core/core.rti", digest(b"core")),
            ),
        )

    def test_relocated_plan_and_fixture_manifest(self):
        plan = recipe(self.root, self.lock)
        other = shutil.copytree(self.root, self.root.parent / "other")
        self.assertEqual(plan, recipe(other, self.lock))
        self.assertEqual(
            plan.argv,
            (
                "tools/bazel",
                "--ignore_all_rc_files",
                "build",
                "--//bazel:rattle=//tools:rattlec",
                "--announce_rc",
                "--run_validations",
                "--lockfile_mode=error",
                "--nofetch",
                "//examples/word_count:word_count",
            ),
        )
        self.assertEqual(
            plan.env, {"SOURCE_DATE_EPOCH": "1700000000", "TZ": "UTC", "LC_ALL": "C"}
        )
        self.assertEqual(plan.outputs, (OUTPUT,))
        self.assertRegex(plan.inputs_sha256, "^[0-9a-f]{64}$")
        self.assertEqual(plan.proof, "requested")
        payload = PayloadV1(
            origin="fixture",
            revision=self.lock.revision,
            target=plan.argv[-1],
            compiler_sha256=self.lock.compiler_sha256,
            libraries=self.lock.libraries,
            files=(PayloadFile(plan.outputs[0], digest(b"fake binary"), 0o755),),
            platform="linux-x86_64",
            proof=plan.proof,
            assumptions_sha256=digest(b"fixture"),
        )
        self.assertEqual(PayloadV1.from_json(payload.canonical_json()), payload)
        with self.assertRaises(ValueError):
            payload.require_release_origin()

    def test_each_input_is_required_and_checked(self):
        for name, data in self.inputs.items():
            with self.subTest(name=name):
                path = self.root / name
                path.unlink()
                with self.assertRaises(ValueError):
                    recipe(self.root, self.lock)
                path.write_bytes(data + b"changed")
                with self.assertRaises(ValueError):
                    recipe(self.root, self.lock)
                path.write_bytes(data)

    def test_new_compiler_pin_changes_identity(self):
        before = recipe(self.root, self.lock)
        (self.root / "tools/rattlec").write_bytes(b"other")
        after = recipe(self.root, replace(self.lock, compiler_sha256=digest(b"other")))
        self.assertNotEqual(before.inputs_sha256, after.inputs_sha256)

    def test_invalid_lock(self):
        for lock in (
            replace(self.lock, revision="a" * 40),
            replace(self.lock, flags=("--norun_validations",)),
            replace(self.lock, outputs=(OUTPUT, "other")),
            replace(self.lock, image_sha256="latest"),
            replace(self.lock, epoch=-1),
            replace(self.lock, workspace=self.lock.workspace[1:]),
            replace(self.lock, libraries=self.lock.libraries[1:]),
            replace(self.lock, libraries=self.lock.libraries * 2),
        ):
            with self.subTest(lock=lock), self.assertRaises(ValueError):
                recipe(self.root, lock)

    def test_relocked_wrong_target_dependency_or_extra_rule(self):
        for data in (
            RULE.replace(b"word_count", b"other"),
            RULE.replace(b"//library/std", b"//library/other"),
            RULE + RULE,
            RULE + b"genrule(name='extra')",
            b"bad(",
        ):
            (self.root / BUILD).write_bytes(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                recipe(self.root, replace(self.lock, build_sha256=digest(data)))

    def test_undeclared_input_and_linked_directory(self):
        extra = self.root / ".bazelrc"
        extra.touch()
        with self.assertRaises(ValueError):
            recipe(self.root, self.lock)
        extra.unlink()
        tools = self.root / "tools"
        moved = tools.rename(self.root.parent / "elsewhere")
        tools.symlink_to(moved, target_is_directory=True)
        with self.assertRaises(ValueError):
            recipe(self.root, self.lock)

    def test_only_declared_output(self):
        export = self.root.parent / "export"
        binary = export / OUTPUT
        binary.parent.mkdir(parents=True)
        with self.assertRaises(ValueError):
            verify_outputs(export)
        binary.write_bytes(b"fake binary")
        verify_outputs(export)
        (export / "surprise").touch()
        with self.assertRaises(ValueError):
            verify_outputs(export)

    def test_comparison_uses_relocated_recipe_evidence(self):
        from standalone.build.reproduce import compare
        from standalone.build.wheel import WheelSpec, write

        jobs = []
        for name in ("a", "b"):
            root = self.root.parent / name
            staged = shutil.copytree(self.root, root / "staged")
            plan = recipe(staged, self.lock)
            tree = root / "export"
            output = tree / plan.outputs[0]
            output.parent.mkdir(parents=True)
            output.write_bytes(b"fixture")
            verify_outputs(tree)
            wheel = write(WheelSpec("demo", "1", root / "dist"), tree, self.lock.epoch)
            jobs.append(
                {
                    "root": str(root),
                    "run_id": name,
                    "cache_id": name,
                    "completed": True,
                    "executable": str(output),
                    "unsigned_wheel": str(wheel.wheel_path),
                    "input_lock": asdict(plan),
                }
            )
        self.assertTrue(compare(*jobs))
        (self.root / "tools/rattlec").write_bytes(b"other")
        changed = recipe(
            self.root, replace(self.lock, compiler_sha256=digest(b"other"))
        )
        jobs[1]["input_lock"] = asdict(changed)
        self.assertFalse(compare(*jobs).inputs_match)

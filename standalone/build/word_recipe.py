"""Plan an offline word_count build from a closed, synthetic workspace.

Run argv from the staged root in the image identified by the trusted lock.
The marker files represent producer observations in this fixture. Planning
neither executes Bazel nor attests a successful proof.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from .manifest import Library

REVISION = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
TARGET = "//examples/word_count:word_count"
OUTPUT = "bazel-bin/examples/word_count/word_count"
FLAGS = (
    "--//bazel:rattle=//tools:rattlec",
    "--announce_rc",
    "--run_validations",
    "--lockfile_mode=error",
    "--nofetch",
)
BUILD = "examples/word_count/BUILD.bazel"
MAIN = "examples/word_count/src/main.rt"
BAZEL = "tools/bazel"
COMPILER = "tools/rattlec"
MODULE_LOCK = "MODULE.bazel.lock"


@dataclass(frozen=True)
class WordLock:
    revision: str
    image_sha256: str
    epoch: int
    bazel_sha256: str
    compiler_sha256: str
    build_sha256: str
    main_sha256: str
    module_lock_sha256: str
    cargo_lock_sha256: str
    libraries: tuple[Library, ...]
    workspace: tuple[Library, ...]
    flags: tuple[str, ...] = FLAGS
    outputs: tuple[str, ...] = (OUTPUT,)


@dataclass(frozen=True)
class Recipe:
    argv: tuple[str, ...]
    env: dict[str, str]
    outputs: tuple[str, ...]
    inputs_sha256: str
    proof: str


def _inventory(root: Path) -> set[str]:
    """Walk the private staging tree without following links."""
    paths = set()
    pending = [root]
    while pending:
        directory = pending.pop()
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("expected a staged directory")
        for entry in directory.iterdir():
            if entry.is_symlink():
                raise ValueError("unexpected symlink")
            if entry.is_dir():
                pending.append(entry)
            elif entry.is_file():
                paths.add(entry.relative_to(root).as_posix())
            else:
                raise ValueError("unexpected special file")
    return paths


def _check_target(data: bytes) -> None:
    # Only accept the example's literal Starlark subset. Never execute BUILD.
    expected = """
load("//bazel:rules.bzl", "rattle_binary")
rattle_binary(name="word_count", deps=["//library/std"])
"""
    try:
        tree = ast.parse(data.decode("utf-8"))
    except SyntaxError as error:
        raise ValueError("invalid BUILD.bazel") from error
    if ast.dump(tree) != ast.dump(ast.parse(expected)):
        raise ValueError(f"expected only {TARGET} with the std dependency")


def recipe(source: Path, lock: WordLock) -> Recipe:
    """Verify each staged input against an independently supplied producer lock."""
    if lock.revision != REVISION or lock.flags != FLAGS or lock.outputs != (OUTPUT,):
        raise ValueError("revision, flags or declared outputs drifted")
    if type(lock.epoch) is not int or lock.epoch < 0:
        raise ValueError("invalid source epoch")
    if not re.fullmatch("[0-9a-f]{64}", lock.image_sha256):
        raise ValueError("expected an image digest")

    files = {
        BUILD: lock.build_sha256,
        MAIN: lock.main_sha256,
        MODULE_LOCK: lock.module_lock_sha256,
        "Cargo.lock": lock.cargo_lock_sha256,
        BAZEL: lock.bazel_sha256,
        COMPILER: lock.compiler_sha256,
    }
    for item in lock.workspace:
        if item.path in files or not (
            item.path in {"MODULE.bazel", "BUILD.bazel", "tools/BUILD.bazel"}
            or item.path.startswith("bazel/")
        ):
            raise ValueError("invalid or duplicate workspace input")
        files[item.path] = item.sha256
    required = {
        "MODULE.bazel",
        "bazel/BUILD.bazel",
        "bazel/rules.bzl",
        "tools/BUILD.bazel",
    }
    if not required.issubset(files):
        raise ValueError("missing workspace definitions")
    for library in lock.libraries:
        if not library.path.startswith("library/") or library.path in files:
            raise ValueError("invalid or duplicate library")
        files[library.path] = library.sha256
    if not {"library/std/std.rti", "library/std/BUILD.bazel"}.issubset(files):
        raise ValueError("missing std library")

    markers = {
        "REVISION": REVISION,
        "IMAGE": f"sha256:{lock.image_sha256}",
        "SOURCE_DATE_EPOCH": str(lock.epoch),
    }
    if _inventory(source) != files.keys() | markers.keys():
        raise ValueError("missing or undeclared staged file")
    for path, value in markers.items():
        if (source / path).read_bytes() != (value + "\n").encode():
            raise ValueError(f"producer record drift: {path}")
    for path, digest in files.items():
        data = (source / path).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"input drift: {path}")
        if (
            path == "tools/BUILD.bazel"
            and data.strip() != b'exports_files(["rattlec"])'
        ):
            raise ValueError("compiler label must export tools/rattlec")
        if path == BUILD:
            _check_target(data)

    argv = (BAZEL, "--ignore_all_rc_files", "build", *lock.flags, TARGET)
    env = {"SOURCE_DATE_EPOCH": str(lock.epoch), "LC_ALL": "C", "TZ": "UTC"}
    proof = "requested"
    inputs = {"lock": asdict(lock), "argv": argv, "env": env, "proof": proof}
    wire = json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()
    return Recipe(argv, env, lock.outputs, hashlib.sha256(wire).hexdigest(), proof)


def verify_outputs(root: Path) -> None:
    """Check the isolated export tree after a producer run."""
    if _inventory(root) != {OUTPUT}:
        raise ValueError("missing or undeclared word_count output")

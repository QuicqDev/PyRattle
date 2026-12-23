"""Compare reused and empty .dev state in a disposable pinned Rattle workspace."""

import argparse
import filecmp
import json
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

from pyrattl.incremental import IncrementalTrials, TrialComparison
from pyrattl.project import Project

# Adapted from tests/prover/dev/check.sh at 3237c1496bb7566637d2bacf51c67d8c984d4e56.
_BUILD = """load("//bazel:rules.bzl", "rattle_library")
rattle_library(name = "edited", deps = ["//{package}/dep:below"], needs_type_depth = {depth})
"""
_SOURCE = """pub fn same() -> u8 ensures {{ result ≡ 1 }} {{ {body} }}
pub fn sample() -> u8 ensures {{ result ≡ 1 }} {{ 1 }}
"""
_DEP = "pub fn one() -> u8 ensures {{ result ≡ {n} }} {{ {n} }}\n"


def record(folder: Path, pair: TrialComparison, expected: bytes | None) -> None:
    folder.mkdir()
    summary = {
        "prefix": pair.repeated.prefix,
        "launcher": Path(pair.repeated.command.argv[0]).read_text(),
        "inputs": {str(path): digest for path, digest in pair.input_sha256},
        "differences": pair.differences,
        "diagnostics": pair.diagnostics,
    }
    for name, result in (("repeated", pair.repeated), ("fresh", pair.fresh)):
        command = result.command
        summary[name] = {
            "argv": command.argv,
            "exit": command.returncode,
            "matching_functions": result.matching_functions,
        }
        (folder / f"{name}.stdout").write_bytes(command.stdout)
        (folder / f"{name}.stderr").write_bytes(command.stderr)
    (folder / "comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(folder.name, pair.differences, pair.diagnostics, flush=True)

    # Bazel emits paths, progress and timings before the .dev script starts.
    # Retain both complete streams and compare Rattle's diagnostic text separately.
    left, right = pair.repeated.command, pair.fresh.command
    if set(pair.differences) - {"stderr"}:
        raise RuntimeError(f"Trial results differ in {folder}")
    if expected is None:
        marker = (
            f"edited passes its trial, given --only {pair.repeated.prefix}.".encode()
        )
        if pair.diagnostics or not left.stdout.startswith(marker):
            raise RuntimeError(f"Missing successful trial execution in {folder}")
    else:
        if left.returncode <= 0 or pair.diagnostics != (
            f"repeated: exit {left.returncode}",
            f"fresh: exit {right.returncode}",
        ):
            raise RuntimeError(f"Unexpected failure or state in {folder}")
        if pair.repeated.prefix == "absent" and pair.repeated.matching_functions != ():
            raise RuntimeError(f"Missing no-match diagnostic in {folder}")

    def diagnostics(data: bytes) -> bytes:
        header = re.search(rb"^(?:error|note): ", data, re.MULTILINE)
        return data[header.start() :] if header else b""

    diagnostic = diagnostics(left.stderr)
    has_error = re.search(rb"^error: ", diagnostic, re.MULTILINE) is not None
    if (
        diagnostic != diagnostics(right.stderr)
        or has_error != (expected is not None)
        or (expected is not None and expected not in diagnostic)
    ):
        raise RuntimeError(f"Unexpected trial diagnostics in {folder}")


def run(root: Path, bazel: Path, report: Path, alternate: Path | None) -> None:
    compiler = root / "build/rattle"
    report.mkdir()
    with tempfile.TemporaryDirectory(dir=root, prefix="pyrattl_") as directory:
        package = Path(directory)
        dep = package / "dep"
        proof = root / "tests/prover/dev/proofs/Lib.antt"
        inputs = [compiler, root / ".bazelrc", root / "bazel/dev.bzl"]
        for crate in (package, dep):
            (crate / "src").mkdir(parents=True)
            (crate / "proofs").mkdir()
            tactic = crate / "proofs/Lib.antt"
            shutil.copyfile(proof, tactic)
            inputs.extend((crate / "BUILD.bazel", crate / "src/lib.rt", tactic))
        build = package / "BUILD.bazel"
        source = package / "src/lib.rt"
        dependency = dep / "src/lib.rt"
        (dep / "BUILD.bazel").write_text(
            'load("//bazel:rules.bzl", "rattle_library")\nrattle_library(name = "below")\n'
        )
        build.write_text(_BUILD.format(package=package.name, depth=-1))
        source.write_text(_SOURCE.format(body="below::one()"), encoding="utf-8")
        dependency.write_text(_DEP.format(n=1), encoding="utf-8")
        if alternate is not None:
            if filecmp.cmp(alternate, compiler, shallow=False):
                raise ValueError("Expected a distinct compatible alternate compiler")
            tool = package / "tool"
            tool.mkdir()
            shutil.copyfile(alternate, tool / "input")
            (tool / "BUILD.bazel").write_text(
                'genrule(name="alternate", srcs=["input"], outs=["rattle"], '
                'cmd="cp $< $@", executable=True, visibility=["//visibility:public"])\n'
            )
            inputs.extend((tool / "input", tool / "BUILD.bazel"))
        launcher = package / "launch"
        launcher.write_text(f'#!/bin/sh\nexec {shlex.quote(str(bazel))} "$@"\n')
        launcher.chmod(0o700)
        project = Project(root, bazel=launcher, timeout=1800)
        target = f"//{package.name}:edited"
        with IncrementalTrials(project, target, inputs=[*inputs, bazel]) as trials:

            def compare(
                label: str, prefix: str = "same", error: bytes | None = None
            ) -> None:
                record(report / label, trials.compare(prefix=prefix), error)

            compare("seed")
            compare("unchanged")
            source.write_text(_SOURCE.format(body="2"), encoding="utf-8")
            compare("source", error=b"`same` has goals")
            compare("other", "sample")
            compare("multiple", "sa", b"`same` has goals")
            source.write_text(_SOURCE.format(body="below::one()"), encoding="utf-8")
            compare("restored")
            dependency.write_text(_DEP.format(n=2), encoding="utf-8")
            compare("dependency", error=b"`same` has goals")
            dependency.write_text(_DEP.format(n=1), encoding="utf-8")
            compare("dependency-restored")
            build.write_text(_BUILD.format(package=package.name, depth=256))
            compare("configuration")
            compare("missing", "absent", b"no function's name starts with `absent`")
            compare("recovered")
            if alternate is None:
                print("Toolchain change skipped (no alternate compiler supplied).")
                return
            launcher.write_text(
                f"#!/bin/sh\nshift\nexec {shlex.quote(str(bazel))} run "
                f'--//bazel:rattle=//{package.name}/tool:alternate "$@"\n'
            )
            compare("toolchain")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--bazel", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--alternate-compiler", type=Path)
    args = parser.parse_args()
    try:
        run(
            args.root.absolute(),
            args.bazel.absolute(),
            args.report,
            args.alternate_compiler,
        )
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))

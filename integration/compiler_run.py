"""Compile and execute the pinned bank example with trusted, prepared inputs."""

import argparse
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from pyrattl.compiler import CompileError, compile_binary
from pyrattl.project import Project

# anthropics/rattle 3237c1496bb7566637d2bacf51c67d8c984d4e56
_BANK = Path("tests/first_programs/bank/src/main.rt")
_SOURCE_SHA256 = "51d249799791935f370a1824c1e87b4c4331b8cd3838018a09d555f278c206a2"
_NAMES = ("core", "os", "access", "heap", "global", "alloc", "std")
# tests/first_programs/bank/expected.txt
_EXPECTED = b"""transfer failed: needed 900.00 but had 55.25
transfer failed: no account with id 7
moved 0.05 from #2 to #1
#1 Ines        95.30
#2 Tomas       55.20
total: 150.50
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--library-dir", required=True, type=Path)
    parser.add_argument(
        "--scratch-dir",
        type=Path,
        help="existing executable filesystem for bank output",
    )
    parser.add_argument("--sha256", nargs=2, action="append", metavar=("PATH", "HEX"))
    parser.add_argument(
        "--allow-unproved",
        action="store_true",
        required=True,
        help="compile and run code with all proofs skipped",
    )
    args = parser.parse_args()
    project = Project(args.root, rattle=args.compiler)
    libraries = {name: args.library_dir / name / f"{name}.rti" for name in _NAMES}
    expected = {project.root / _BANK: _SOURCE_SHA256}
    for value, digest in args.sha256 or ():
        path = project.root / value
        if path in expected:
            parser.error(f"Duplicate digest for {path}")
        expected[path] = digest

    scratch = (
        args.scratch_dir.resolve(strict=True) if args.scratch_dir else project.root
    )
    with tempfile.TemporaryDirectory(dir=scratch) as directory:
        output = Path(directory) / "bank"
        try:
            result = compile_binary(
                project,
                _BANK,
                output=output,
                crate_name="bank",
                libraries=libraries,
                dependencies=("core", "std"),
                allow_unproved=args.allow_unproved,
                expected_sha256=expected,
            )
        except CompileError as exc:
            print(shlex.join(exc.command.argv), file=sys.stderr, flush=True)
            sys.stderr.buffer.write(exc.command.stdout)
            sys.stderr.buffer.write(exc.command.stderr)
            raise
        print(shlex.join(result.command.argv), flush=True)
        if result.proofs_skipped is not True:
            raise RuntimeError("Expected skipped proofs")
        print("Bank compiled with all proofs skipped.", flush=True)
        if set(output.parent.iterdir()) != {output}:
            raise RuntimeError("Unexpected compiler outputs")
        run = result.program.run_bytes(timeout=5, check=False)
        if run.returncode or run.stdout != _EXPECTED:
            raise RuntimeError(
                f"Unexpected bank result: exit {run.returncode}, "
                f"stdout={run.stdout!r}, stderr={run.stderr!r}"
            )
        print("Bank stdout matches the pinned example.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        CompileError,
        OSError,
        RuntimeError,
        ValueError,
        subprocess.TimeoutExpired,
    ) as error:
        sys.exit(str(error))

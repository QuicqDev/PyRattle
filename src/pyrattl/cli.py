"""Redacted command-line diagnostics for trusted local projects."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from .project import Project, validate_target
from .toolchain import discover

_FILES = (
    "README.md",
    "main.py",
    "BUILD.bazel",
    "MODULE.bazel",
    ".bazelversion",
    "src/main.rt",
)


def init(destination: Path) -> None:
    """Create a new starter directory without executing any template code."""
    package = Path(__file__).resolve().parent
    source = package / "_template"
    if not source.exists() and package.parent.name == "src":
        source = package.parents[1] / "templates" / "starter"
    # Read the complete allowlist before touching the destination.
    files = {name: (source / name).read_bytes() for name in _FILES}
    destination.mkdir()
    (destination / "src").mkdir()
    for name, content in files.items():
        with (destination / name).open("xb") as stream:
            stream.write(content)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse errors can include arbitrary argument values.
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. See --help for required options and syntax.\n")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(allow_abbrev=False, prog="python -m pyrattl", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    doctor = commands.add_parser(
        "doctor",
        allow_abbrev=False,
        help="inspect local tools without running them by default",
    )
    for tool in ("rattle", "antt", "bazel"):
        doctor.add_argument(
            f"--{tool}",
            metavar="FILE",
            help=f"select a local {tool} file instead of PATH",
        )
    doctor.add_argument(
        "--probe-versions",
        action="store_true",
        help="run --version only on explicitly selected trusted AnTT or native Bazel",
    )
    starter = commands.add_parser(
        "init", allow_abbrev=False, help="create a starter project offline"
    )
    starter.add_argument(
        "destination", type=Path, help="new directory under an existing parent"
    )
    for name, summary in (
        ("build", "build and locate a Rattle binary"),
        ("verify", "request proof checks and require a verified verdict"),
        ("test", "check a declared test target and report cache use"),
    ):
        command = commands.add_parser(
            name, allow_abbrev=False, help=summary, description=summary
        )
        command.add_argument("target", help="one explicit //pkg:name or //:name label")
        command.add_argument(
            "--root", default=".", help="trusted workspace (default: current directory)"
        )
        command.add_argument(
            "--bazel",
            required=True,
            metavar="FILE",
            help="trusted native Bazel path, relative to the workspace or absolute",
        )
        command.add_argument(
            "--timeout",
            type=float,
            default=300,
            help="positive timeout in seconds (default: 300)",
        )
    return parser


def _doctor(args: argparse.Namespace) -> int:
    report = discover(
        rattle=args.rattle,
        antt=args.antt,
        bazel=args.bazel,
        probe_versions=args.probe_versions,
    )
    ok = report.unsupported_host is None
    if ok:
        print("Host OS and architecture match x86-64 Linux. CPU features unchecked.")
    else:
        print("Unsupported host. Use x86-64 Linux for Rattle.")
    for name, tool in (
        ("rattle", report.rattle),
        ("antt", report.antt),
        ("bazel", report.bazel),
    ):
        if tool.status in ("missing", "unusable"):
            print(f"{name} {tool.status}. Supply --{name} with an executable file.")
            ok = False
        elif tool.status == "unsupported":
            print(f"{name} unsupported ({tool.version}). Use native Bazel 9.3.1.")
            ok = False
        elif tool.status == "detected":
            print(f"{name} detected {tool.version}")
        elif name == "rattle":
            print("rattle found. Version unknown. Check the revision separately.")
        elif args.probe_versions and getattr(args, name) is not None:
            print(
                f"{name} version unknown. Check the trusted binary and its --version banner."
            )
            if name == "bazel":
                print("Use native Bazel 9.3.1 and avoid Bazelisk.")
            ok = False
        else:
            print(
                f"{name} found. Version unknown. To query a trusted file use --{name} FILE --probe-versions."
            )
    return int(not ok)


def _project(args: argparse.Namespace) -> int:
    project = Project(args.root, bazel=args.bazel, timeout=args.timeout)
    path = project.bazel
    if (
        path is None
        or path.stem.lower() == "bazelisk"
        or path.resolve().stem.lower() == "bazelisk"
    ):
        print(
            "Supply trusted native Bazel with --bazel. Bazelisk may download tools.",
            file=sys.stderr,
        )
        return 1
    if args.command == "build":
        result = project.build(args.target)
        if result.command.returncode:
            print(
                f"Build failed (Bazel exit {result.command.returncode}). Check local build diagnostics."
            )
            return 1
        if result.program is None:
            print(
                "Build exited successfully without a confirmed executable. Check target outputs and Bazel events."
            )
            return 1
        print("Build succeeded. Executable located. Proof status unchecked.")
        return 0
    if args.command == "verify":
        report = project.check(args.target)
        print(
            f"Proof verdict: {report.verdict} (Bazel exit {report.command.returncode})"
        )
        return int(report.verdict != "verified")
    tests = project.test(args.target)
    print(f"Test status: {tests.status} (Bazel exit {tests.command.returncode})")
    return int(tests.status not in ("passed", "cached"))


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI, returning a process exit status."""
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "doctor":
            if args.probe_versions and args.antt is None and args.bazel is None:
                print(
                    "--probe-versions requires --antt FILE or --bazel FILE.",
                    file=sys.stderr,
                )
                return 2
            return _doctor(args)
        if args.command == "init":
            try:
                init(args.destination)
            except OSError:
                print(
                    "Cannot create starter. Check the installed template, parent permissions and that the destination is new.",
                    file=sys.stderr,
                )
                return 1
            print("Starter created. Review README.md before building //:program.")
            return 0
        try:
            validate_target(args.target)
        except ValueError:
            print(
                "Expected one explicit //pkg:name or //:name target.", file=sys.stderr
            )
            return 2
        return _project(args)
    except subprocess.TimeoutExpired:
        print(
            "Bazel timed out. Check the workspace or adjust --timeout.", file=sys.stderr
        )
    except (ValueError, OverflowError):
        print(
            "Check paths and supply a positive finite --timeout in seconds.",
            file=sys.stderr,
        )
        return 2
    except (OSError, RuntimeError):
        print(
            "Check the workspace, executable paths and file permissions.",
            file=sys.stderr,
        )
    return 1

"""Redacted command-line diagnostics for trusted local projects."""

from __future__ import annotations

import argparse
import math
import os
import subprocess
import sys
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import NoReturn

from .project import Project, validate_target
from .signatures import ManifestError, load_manifest
from .toolchain import _BAZEL_PIN, discover

_FILES = (
    "README.md",
    "main.py",
    "BUILD.bazel",
    "MODULE.bazel",
    ".bazelversion",
    "src/main.rt",
)


_VERIFY_LIMIT = "Current evidence cannot establish verified status. Expect exit 1 even after a successful build."


class _TemplateError(OSError):
    """The packaged starter could not be read."""


def init(destination: Path) -> None:
    """Create a new starter directory without executing any template code."""
    package = Path(__file__).resolve().parent
    source = package / "_template"
    if not source.exists() and package.parent.name == "src":
        source = package.parents[1] / "templates" / "starter"
    # Read the complete allowlist before touching the destination.
    try:
        files = {name: (source / name).read_bytes() for name in _FILES}
    except OSError as exc:
        raise _TemplateError from exc
    destination.mkdir()
    (destination / "src").mkdir()
    for name, content in files.items():
        with (destination / name).open("xb") as stream:
            stream.write(content)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse errors can include arbitrary argument values.
        self.print_usage(sys.stderr)
        detail = "Unknown option or unexpected argument. See --help for syntax."
        if message.startswith("argument command:"):
            detail = "Unknown command. See --help for available commands."
        elif message.startswith("the following arguments are required:"):
            required = message.partition(": ")[2].split(", ")
            if all(
                item in {"command", "destination", "target", "--bazel"}
                for item in required
            ):
                detail = "Required arguments missing: " + ", ".join(required)
        else:
            for option in ("--root", "--bazel", "--rattle", "--antt", "--timeout"):
                if message.startswith(f"argument {option}:"):
                    detail = f"Supply a value for {option}."
                    break
        self.exit(2, detail + "\n")


def _parser() -> argparse.ArgumentParser:
    prog = "python -m pyrattl" if Path(sys.argv[0]).name == "__main__.py" else "pyrattl"
    parser = _Parser(allow_abbrev=False, prog=prog, description=__doc__)
    try:
        release = version("pyrattl")
    except PackageNotFoundError:
        release = "unknown (source checkout)"
    parser.add_argument("--version", action="version", version=f"pyrattl {release}")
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
    manifest = commands.add_parser(
        "manifest",
        aliases=["validate-manifest"],
        allow_abbrev=False,
        help="validate a versioned signature manifest",
    )
    manifest.add_argument("path", type=Path, help="JSON signature manifest")
    manifest.add_argument(
        "--allow-unknown",
        action="store_true",
        help="permit forward-compatible unknown manifest and signature fields",
    )
    for name, summary in (
        ("build", "build and locate a Rattle binary"),
        ("verify", "request proof checks and require a verified verdict"),
        ("test", "check a declared test target and report cache use"),
    ):
        command = commands.add_parser(
            name,
            allow_abbrev=False,
            help=summary,
            description=summary,
            epilog=_VERIFY_LIMIT if name == "verify" else None,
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
            default="300",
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
            if getattr(args, name) is None:
                print(
                    f"{name} {tool.status} on PATH. Supply --{name} with an executable file."
                )
            else:
                cause = (
                    "file not found"
                    if tool.status == "missing"
                    else "check file type and execute permissions"
                )
                print(
                    f"{name} {tool.status}. --{name} {cause}. Relative paths start in the current directory."
                )
            ok = False
        elif tool.status == "unsupported":
            print(
                f"bazel incompatible ({tool.version}). "
                f"Use --bazel FILE with native Bazel {_BAZEL_PIN}."
            )
            ok = False
        elif tool.status == "detected":
            detail = (
                "Matches the pinned version."
                if name == "bazel"
                else "Compatibility unverified. Check your project's AnTT requirements."
            )
            print(f"{name} detected {tool.version}. {detail}")
        elif name == "rattle":
            print(
                "rattle unverified. No version flag. "
                "Check the compiler's source revision against the pin in docs/toolchain.md."
            )
        elif args.probe_versions and getattr(args, name) is not None:
            if name == "bazel":
                print(
                    "bazel unverified. No recognized version. "
                    f"Check --bazel points to native Bazel {_BAZEL_PIN}. "
                    "Bazelisk is skipped because it may download tools."
                )
            else:
                print(
                    "antt unverified. No recognized version. "
                    "Check that the trusted file runs with --version and prints "
                    "antt X.Y.Z (build STAMP)."
                )
            ok = False
        else:
            binary = "native Bazel" if name == "bazel" else "AnTT"
            print(
                f"{name} unverified. Version not requested. "
                f"To probe trusted {binary}, use --{name} FILE --probe-versions."
            )
    return int(not ok)


def _project(args: argparse.Namespace) -> int:
    try:
        timeout = float(args.timeout)
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError
    except ValueError:
        print(
            "--timeout requires a positive finite number of seconds.", file=sys.stderr
        )
        return 2
    try:
        project = Project(args.root, bazel=args.bazel, timeout=timeout)
    except FileNotFoundError:
        print("--root directory not found.", file=sys.stderr)
        return 1
    except NotADirectoryError:
        print("--root must be a directory.", file=sys.stderr)
        return 1
    except OSError:
        print("Cannot access --root. Check directory permissions.", file=sys.stderr)
        return 1
    path = project.bazel
    assert path is not None
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError:
        print(
            "--bazel file not found. Relative paths start at --root.", file=sys.stderr
        )
        return 1
    except (OSError, RuntimeError):
        print(
            "Cannot resolve --bazel. Check directories, permissions and links relative to --root.",
            file=sys.stderr,
        )
        return 1
    if path.stem.lower() == "bazelisk" or resolved.stem.lower() == "bazelisk":
        print(
            "Supply trusted native Bazel 9.3.1 with --bazel. Bazelisk may download tools.",
            file=sys.stderr,
        )
        return 1
    if not path.is_file() or not os.access(path, os.X_OK):
        print(
            "--bazel must be an executable file. Relative paths start at --root.",
            file=sys.stderr,
        )
        return 1
    method = "check" if args.command == "verify" else args.command

    def hint(field: str) -> str:
        return f"Rerun privately in Python with pyrattl.Project(root, bazel=path).{method}(target).{field} (may contain secrets)."

    if args.command == "build":
        result = project.build(args.target)
        if result.command.returncode:
            field = "command.stderr" if result.command.stderr else "diagnostics"
            print(
                f"Build failed (Bazel exit {result.command.returncode}). {hint(field)}"
            )
            return 1
        if result.program is None:
            print(
                "Build exited successfully without a confirmed executable. Check target outputs and Bazel events. "
                + hint("diagnostics")
            )
            return 1
        print("Build succeeded. Executable located. Proof status unchecked.")
        return 0
    if args.command == "verify":
        report = project.check(args.target)
        print(
            f"Proof verdict: {report.verdict} (Bazel exit {report.command.returncode})"
        )
        if report.verdict == "indeterminate":
            print(_VERIFY_LIMIT)
        if report.command.returncode:
            print(hint("command.stderr" if report.command.stderr else "diagnostics"))
        return int(report.verdict != "verified")
    tests = project.test(args.target)
    if tests.status == "missing":
        if tests.command.returncode:
            print(
                f"Bazel failed (exit {tests.command.returncode}) without producing a test report."
            )
        else:
            print("Bazel exited successfully without producing a test report.")
    else:
        print(f"Test status: {tests.status} (Bazel exit {tests.command.returncode})")
    if tests.status in ("passed", "cached"):
        return 0
    if tests.command.stderr:
        print(hint("command.stderr"))
    return 1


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
            except _TemplateError:
                reason = (
                    "Cannot read the starter template. Check the wheel installation."
                )
            except FileExistsError:
                reason = "Destination already exists. Choose a new directory."
            except FileNotFoundError:
                reason = "Parent directory missing. Create it first."
            except NotADirectoryError:
                reason = "A parent path is not a directory."
            except PermissionError:
                reason = "Permission denied. Check parent directory permissions."
            except OSError:
                reason = "Cannot write starter files. Check disk space and permissions."
            else:
                print("Starter created. Review README.md before building //:program.")
                return 0
            print(reason, file=sys.stderr)
            return 1
        if args.command in {"manifest", "validate-manifest"}:
            try:
                loaded = load_manifest(args.path, strict=not args.allow_unknown)
            except ManifestError as exc:
                print(f"Manifest rejected. {exc}", file=sys.stderr)
                return 2
            print(
                f"Manifest valid. Version {loaded.version}; "
                f"{len(loaded.signatures)} signature(s)."
            )
            return 0
        try:
            validate_target(args.target)
        except ValueError:
            print(
                "Expected one explicit //pkg:name or //:name target.", file=sys.stderr
            )
            return 2
        try:
            return _project(args)
        except OSError:
            print(
                "Cannot run --bazel. Check executable format and permissions, paths relative to --root and temporary directory access.",
                file=sys.stderr,
            )
            return 1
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

"""Opt-in external Rattle acceptance. See docs/project-regressions.md."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Literal

from pyrattl._bep import _object, _records
from pyrattl.build import BuildResult
from pyrattl.compiler import CompileError, compile_binary
from pyrattl.compiler_diagnostics import Diagnostic
from pyrattl.project import CommandResult, Project
from pyrattl.proof import ProofReport

LIBRARIES = ("core", "os", "access", "heap", "global", "alloc", "std")
INVALID = "invalid/src/main.rt"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def workspace(root: Path, rattle: Path) -> None:
    """Recreate tests/outside with an absolute override and isolated packages."""
    root.mkdir()
    (root / "MODULE.bazel").write_text(
        'bazel_dep(name = "rattle")\n'
        f'local_path_override(module_name = "rattle", path = {json.dumps(str(rattle))})\n'
    )
    (root / ".bazelversion").write_text("9.3.1\n")
    (root / ".bazelrc").write_text(
        "build --jobs=2 --color=no\ntest --test_output=errors --nocache_test_results\n"
    )
    for package, name, source in (
        ("", "program", "fn main() {}"),
        ("invalid", "invalid", "struct Point { x u8 }\nfn main() {}"),
        ("proof", "claim", "fn main() { prove! { ⊥ }; }"),
        ("skip", "unchecked", "fn main() {}"),
    ):
        folder = root / package
        (folder / "src").mkdir(parents=True)
        (folder / "src/main.rt").write_text(source + "\n", encoding="utf-8")
        mode = ", proved = False" if package == "skip" else ""
        (folder / "BUILD.bazel").write_text(
            'load("@rattle//bazel:rules.bzl", "rattle_binary")\n'
            f'rattle_binary(name = "{name}", deps = ["@rattle//library/std"]{mode})\n'
        )
    (root / "native/src").mkdir(parents=True)
    (root / "native/src/lib.rt").write_text(
        "#[test]\nfn deliberate_failure() -> u8 { 1 }\n"
    )
    (root / "native/BUILD.bazel").write_text(
        'load("@rattle//bazel:rules.bzl", "rattle_library", "rattle_test")\n'
        'rattle_library(name = "sample", deps = ["@rattle//library/std"])\n'
        'rattle_test(name = "checks", crate = ":sample", size = "small")\n'
    )


class RecordedProject(Project):
    """Save even a rejected command's evidence before temporary files disappear."""

    def __init__(self, out: Path, bazel: Path, rattle: Path, timeout: float) -> None:
        super().__init__(out / "workspace", bazel=bazel, rattle=rattle, timeout=timeout)
        self.out = out
        self.case: str

    def build(self, target: str) -> BuildResult:
        self.built = super().build(target)
        return self.built

    def invoke(self, tool: Literal["bazel", "rattle"], *args: str) -> CommandResult:
        folder = self.out / self.case
        folder.mkdir()
        result = super().invoke(tool, *args)
        (folder / "stdout").write_bytes(result.stdout)
        (folder / "stderr").write_bytes(result.stderr)
        (folder / "command.json").write_text(
            json.dumps(
                {
                    "argv": result.argv,
                    "cwd": str(result.cwd),
                    "returncode": result.returncode,
                },
                indent=2,
            )
        )
        for arg in args:
            if arg.startswith("--build_event_json_file="):
                path = Path(arg.split("=", 1)[1])
                if path.is_file():
                    (folder / "events.jsonl").write_bytes(path.read_bytes())
        self.recorded = result
        return result

    def diagnostics(
        self, command: CommandResult, records: tuple[Diagnostic, ...]
    ) -> None:
        require(command == self.recorded, "Command differs from captured invocation")
        require(b"".join(d.raw for d in records) == command.stderr, "Lost stderr bytes")
        fields = [
            {
                "severity": d.severity,
                "message": d.message,
                "path": d.path,
                "line": d.line,
                "column": d.column,
                "code": d.code,
            }
            for d in records
        ]
        (self.out / self.case / "diagnostics.json").write_text(
            json.dumps(fields, indent=2)
        )


def check_failure(report: ProofReport) -> None:
    require(
        report.command.returncode == 1
        and report.verdict == "failed"
        and not report.outputs,
        "Expected a Bazel build failure",
    )
    finished = failed = False
    for kind, identity, field, data in _records(report.events):
        if kind == "started":
            require(
                field == "started"
                and data.get("uuid") == report.invocation
                and data.get("command") == "build",
                "Missing or inconsistent failure events",
            )
        elif kind == "targetCompleted":
            if (
                identity.get("label") != report.target
                or identity.get("aspect", "") != ""
            ):
                continue
            config = _object(identity.get("configuration")).get("id")
            require(
                not failed
                and not finished
                and isinstance(config, str)
                and bool(config.strip())
                and config != "none"
                and field == "completed"
                and data.get("success", False) is False,
                "Ambiguous failed target completion",
            )
            failed = True
        elif kind == "buildFinished":
            code = _object(data.get("exitCode"))
            require(
                failed
                and not finished
                and not identity
                and field == "finished"
                and data.get("overallSuccess", False) is False
                and code.get("name") == "BUILD_FAILURE"
                and type(code.get("code")) is int
                and code["code"] == 1,
                "Inconsistent build failure",
            )
            finished = True
    require(finished, "Incomplete failure events")


def check_syntax(records: tuple[Diagnostic, ...], source: Path) -> None:
    errors = [d for d in records if d.severity == "error"]
    require(len(errors) == 1, "Expected one syntax error")
    error = errors[0]
    require(
        (error.message, error.line, error.column, error.code)
        == ("expected `:`", 1, 18, None)
        and error.path in (INVALID, str(source)),
        "Unexpected syntax diagnostic",
    )


def run(project: RecordedProject, libraries: Path, *, allow_unproved: bool) -> None:
    require(
        allow_unproved is True, "Standalone and skipped builds require --allow-unproved"
    )
    invocations: set[str] = set()
    first_artifacts: tuple[tuple[Path, str], ...] = ()
    for case, target in (
        ("first", "//:program"),
        ("repeat", "//:program"),
        ("invalid", "//invalid:invalid"),
        ("proof", "//proof:claim"),
        ("skip", "//skip:unchecked"),
    ):
        project.case = case
        skip = case == "skip"
        report = project.check(
            target,
            requested_mode="unproved" if skip else "proved",
            allow_unproved=skip,
        )
        built = project.built
        records = report.compiler_diagnostics
        require(
            report.events == built.events
            and report.freshness == "unbound"
            and report.evidence is None
            and report.actual_mode is None,
            "Unexpected proof evidence",
        )
        project.diagnostics(report.command, records)
        (project.out / case / "report.json").write_text(
            json.dumps(
                {
                    "target": target,
                    "invocation": report.invocation,
                    "verdict": report.verdict,
                    "requested_mode": report.requested_mode,
                    "actual_mode": report.actual_mode,
                    "freshness": report.freshness,
                    "diagnostics": report.diagnostics,
                    "artifacts": [(str(p), h) for p, h in report.artifact_digests],
                },
                indent=2,
            )
        )
        require(
            report.invocation not in invocations,
            "Reused invocation",
        )
        invocations.add(report.invocation)
        if case in ("invalid", "proof"):
            require(
                built.program is None and built.executable is None,
                "Exposed failed build",
            )
            check_failure(report)
            if case == "invalid":
                check_syntax(records, project.root / INVALID)
            else:
                require(
                    any(
                        d.severity == "error"
                        and d.path
                        in (
                            "proof/src/main.rt",
                            str(project.root / "proof/src/main.rt"),
                        )
                        and d.line == 1
                        and d.message
                        in (
                            "`main` has goals that proofs/ doesn't answer",
                            "`main` has goals that its tactic doesn't prove",
                        )
                        and re.search(
                            rb"(?m)^    goal prove(?:, line 1)? : [^\S\r\n]*\S", d.raw
                        )
                        is not None
                        for d in records
                    ),
                    "Expected an unanswered prove! goal in main",
                )
        else:
            require(
                built.program is not None
                and built.executable is not None
                and built.outputs == (built.executable,)
                and len(report.artifact_digests) == 1
                and report.verdict == ("skipped" if skip else "indeterminate")
                and report.command.returncode == 0,
                "Expected a usable build and conservative verdict",
            )
            metrics = [
                data
                for kind, identity, field, data in _records(report.events)
                if kind == field == "buildMetrics" and not identity
            ]
            if case == "first":
                first_artifacts = report.artifact_digests
            elif case == "repeat":
                require(len(metrics) == 1, "Missing build metrics")
                summary = _object(_object(metrics[0]).get("actionSummary"))
                # Proto3 omits zero-valued scalar fields in JSON.
                require(
                    str(summary.get("actionsExecuted", "0")) == "0"
                    and report.artifact_digests == first_artifacts,
                    "Repeat build did not reuse the same output with zero actions",
                )
        print(case, report.verdict)

    project.case = "native"
    native = project.test("//native:checks")
    (project.out / "native/report.json").write_text(
        json.dumps(
            {
                "target": native.target,
                "status": native.status,
                "invocation": native.invocation,
                "configuration": native.configuration,
                "overall_status": native.overall_status,
                "total_runs": native.total_runs,
                "cached_runs": native.cached_runs,
                "attempt_cache_hits": native.attempt_cache_hits,
            },
            indent=2,
        )
    )
    require(
        native.status == "failed"
        and native.invocation not in invocations
        and native.configuration is not None
        and native.events == (project.out / "native/events.jsonl").read_bytes()
        and native.command == project.recorded
        and native.overall_status == "FAILED"
        and native.command.returncode == 3
        and native.total_runs == 1
        and native.cached_runs == 0
        and native.attempt_cache_hits == 0
        and re.search(
            rb"(?m)^FAILED  (?:\w+::)*deliberate_failure: returned an error$",
            native.command.stdout + b"\n" + native.command.stderr,
        )
        is not None,
        "Expected the deliberate native test failure",
    )
    print("native", native.status)

    project.case = "standalone"
    try:
        compile_binary(
            project,
            INVALID,
            output="invalid_program",
            crate_name="invalid",
            libraries={n: libraries / n / f"{n}.rti" for n in LIBRARIES},
            dependencies=("core", "std"),
            allow_unproved=allow_unproved,
        )
    except CompileError as exc:
        project.diagnostics(exc.command, exc.diagnostics)
        require(exc.command.returncode == 1, "Expected a compiler error")
        check_syntax(exc.diagnostics, project.root / INVALID)
    else:
        raise ValueError("Standalone compiler accepted invalid source")
    print("standalone syntax diagnostic matches (proofs skipped)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("bazel", "rattle-root", "libraries", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--allow-unproved", action="store_true", required=True)
    args = parser.parse_args()
    out = args.out.absolute()
    root = args.rattle_root.resolve(strict=True)
    out.mkdir(mode=0o700)
    workspace(out / "workspace", root)
    project = RecordedProject(
        out, args.bazel.absolute(), root / "build/rattle", args.timeout
    )
    run(
        project, args.libraries.resolve(strict=True), allow_unproved=args.allow_unproved
    )


if __name__ == "__main__":
    main()

"""Static consumer of the public API. No executable is needed."""

from pathlib import Path
from subprocess import CompletedProcess

from pyrattl import Program, Project, asyncio_bridge, cli, run, run_json
from pyrattl.build import BuildResult
from pyrattl.incremental import IncrementalResult, IncrementalTrials, TrialComparison
from pyrattl.proof import ProofReport
from pyrattl.testing import TestResult


def consume(program: Path) -> str:
    result: CompletedProcess[str] = run(
        program, "echo", input="hello", timeout=1, stdout_limit=1024
    )
    reply: object = run_json(str(program), {"text": result.stdout}, timeout=1)
    if isinstance(reply, str):
        return reply
    return result.stderr


def invalid_input() -> None:
    # An unused suppression fails the check if the signature becomes untyped.
    run("example", input=b"bytes")  # ty: ignore[invalid-argument-type]


def consume_bytes(program: Path) -> CompletedProcess[bytes]:
    binary = Program(program, stdout_limit=1024, stderr_limit=256)
    return binary.run_bytes(input=b"hello", stderr_limit=0)


def workspace(
    root: Path, bazel: Path, target: str
) -> tuple[BuildResult, TestResult, ProofReport, IncrementalResult]:
    project = Project(root, bazel=bazel)
    return (
        project.build(target),
        project.test(target),
        project.check(target),
        project.check_incremental(target, prefix="io-read"),
    )


def invalid_prefix(project: Project) -> None:
    project.check_incremental("//:app", prefix=42)  # ty: ignore[invalid-argument-type]


async def asynchronous(
    program: Path,
) -> tuple[CompletedProcess[str], CompletedProcess[bytes], object]:
    return (
        await asyncio_bridge.run(program, input="hello"),
        await asyncio_bridge.run_bytes(program, input=b"hello"),
        await asyncio_bridge.run_json(program, {"id": 1}),
    )


def compare(project: Project, source: Path) -> TrialComparison:
    with IncrementalTrials(project, "//:lib", inputs=[source]) as trials:
        return trials.compare(prefix="io-read")


def starter(destination: Path) -> int:
    cli.init(destination)
    return cli.main(["doctor"])

"""Static consumer of the public API. No executable is needed."""

from pathlib import Path
from subprocess import CompletedProcess

from pyrattl import Program, run, run_json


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

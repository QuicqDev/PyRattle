"""Run required integration tests in a disposable, bounded job.

The executable is built and approved by a separate job. This command verifies
those inputs, stages them read-only, and executes the committed entry point.
It never downloads, compiles, restores PR artifacts, or publishes anything.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = Path(
    importlib.util.find_spec("pyrattl").submodule_search_locations[0]
).parent


def isolated_environment(work: Path) -> dict[str, str]:
    env = {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C.UTF-8",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "NO_PROXY": "*",
        "no_proxy": "*",
    }
    for key in ("HOME", "TMPDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        directory = work / key
        directory.mkdir(mode=0o700)
        env[key] = str(directory)
    return env


def git(env: dict[str, str], *args: str) -> bytes:
    return subprocess.check_output(
        ["/usr/bin/git", "--no-replace-objects", *args],
        cwd=ROOT,
        env={**env, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"},
        stdin=subprocess.DEVNULL,
        timeout=10,
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _limits(cpu_seconds: int, memory_bytes: int, file_bytes: int):
    def apply() -> None:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
        resource.setrlimit(resource.RLIMIT_FSIZE, (file_bytes, file_bytes))

    return apply


def _sandbox_command(command: list[str], work: Path, env: dict[str, str]) -> list[str]:
    """Put execution in a read-only, networkless bubblewrap namespace."""
    return [
        "/usr/bin/bwrap",
        "--die-with-parent",
        "--unshare-net",
        "--ro-bind",
        "/usr",
        "/usr",
        "--ro-bind",
        "/bin",
        "/bin",
        "--ro-bind",
        "/lib",
        "/lib",
        "--ro-bind",
        "/lib64",
        "/lib64",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--ro-bind",
        str(work),
        "/input",
        "--ro-bind",
        str(Path(sys.executable).resolve().parent.parent),
        "/python-runtime",
        "--ro-bind",
        str(PACKAGE_DIR),
        "/package",
        "--chdir",
        "/tmp",
        "--setenv",
        "PATH",
        env["PATH"],
        "--setenv",
        "LD_LIBRARY_PATH",
        "/python-runtime/lib",
        "--setenv",
        "PYTHONPATH",
        "/package",
        "--setenv",
        "LC_ALL",
        env["LC_ALL"],
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "TMPDIR",
        "/tmp",
        "--setenv",
        "NO_PROXY",
        "*",
        "--setenv",
        "no_proxy",
        "*",
        "--",
        (
            "/python-runtime/bin/python"
            if command and command[0] == sys.executable
            else command[0]
        ),
        *command[1:],
    ]


def _run_bounded(
    command: list[str],
    *,
    work: Path,
    env: dict[str, str],
    timeout: int,
    cpu_seconds: int,
    memory_bytes: int,
    file_bytes: int,
    network_isolated: bool,
) -> subprocess.CompletedProcess[str]:
    if network_isolated:
        command = _sandbox_command(command, work, env)
        command = [item for item in command if item != "-I"]
    process = subprocess.Popen(
        command,
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        preexec_fn=_limits(cpu_seconds, memory_bytes, file_bytes),
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        stdout, stderr = process.communicate()
        raise subprocess.TimeoutExpired(command, timeout, output=stdout, stderr=stderr)
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def run(
    work: Path,
    revision: str,
    cat: Path,
    digest: str,
    *,
    result_path: Path | None = None,
    cpu_seconds: int = 30,
    memory_bytes: int = 512 * 1024 * 1024,
    file_bytes: int = 16 * 1024 * 1024,
    timeout: int = 30,
    require_network_isolation: bool = False,
) -> int:
    result: dict[str, object] = {
        "trusted_revision": revision,
        "fixture_sha256": digest,
        "stages": {"build": "not_run", "execution": "skipped"},
        "passed": [],
        "failed": [],
        "skipped": [],
    }
    env = isolated_environment(work)
    if require_network_isolation and not Path("/usr/bin/bwrap").is_file():
        raise ValueError("network isolation requires /usr/bin/bwrap")
    if git(env, "rev-parse", "HEAD").strip() != revision.encode():
        raise ValueError("HEAD differs from the trusted revision")
    if (
        git(env, "show", f"{revision}:scripts/trusted_integration.py")
        != Path(__file__).read_bytes()
    ):
        raise ValueError("runner differs from the trusted revision")

    suite = work / "run.py"
    suite.write_bytes(git(env, "show", f"{revision}:integration/run.py"))
    fixture = work / "cat"
    shutil.copyfile(cat, fixture)
    if sha256(fixture) != digest:
        raise ValueError("fixture SHA-256 mismatch")
    fixture.chmod(0o500)
    result["passed"].append("input-verification")

    command = [
        sys.executable,
        "-I",
        "-B",
        "/input/run.py" if require_network_isolation else str(suite),
        "--required",
        "--cat",
        "/input/cat" if require_network_isolation else str(fixture),
    ]
    completed = _run_bounded(
        command,
        work=work,
        env=env,
        timeout=timeout,
        cpu_seconds=cpu_seconds,
        memory_bytes=memory_bytes,
        file_bytes=file_bytes,
        network_isolated=require_network_isolation,
    )
    (work / "stdout").write_text(completed.stdout)
    (work / "stderr").write_text(completed.stderr)
    sys.stdout.write(completed.stdout)
    sys.stderr.write(completed.stderr)
    skipped = re.findall(r"(?:skipped=|\bskipped\b)", completed.stderr, re.IGNORECASE)
    if skipped:
        result["skipped"].append(f"integration-tests ({len(skipped)} skipped)")
    if completed.returncode or skipped:
        result["stages"]["execution"] = "failed"
        result["failed"].append("integration-tests")
    else:
        result["stages"]["execution"] = "passed"
        result["passed"].append("integration-tests")
    result["exit_status"] = completed.returncode
    if result_path:
        result_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        result_path.write_text(json.dumps(result, sort_keys=True) + "\n")
        result_path.chmod(0o600)
    return int(completed.returncode != 0 or bool(skipped))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--trusted-revision", required=True)
    parser.add_argument("--cat", required=True, type=Path)
    parser.add_argument("--cat-sha256", required=True)
    parser.add_argument("--result-json", type=Path)
    parser.add_argument("--cpu-seconds", type=int, default=30)
    parser.add_argument("--memory-mib", type=int, default=512)
    parser.add_argument("--file-mib", type=int, default=16)
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--require-network-isolation", action="store_true")
    args = parser.parse_args()
    if sys.platform != "linux" or platform.machine() != "x86_64":
        parser.error("requires x86-64 Linux")
    if not re.fullmatch("[0-9a-f]{40}", args.trusted_revision):
        parser.error("expected a full lowercase commit SHA")
    if not re.fullmatch("[0-9a-f]{64}", args.cat_sha256):
        parser.error("expected a full lowercase SHA-256")
    if (
        not args.cat.is_absolute()
        or not args.cat.is_file()
        or not os.access(args.cat, os.X_OK)
    ):
        parser.error("--cat must be an absolute path to an executable file")
    if min(args.cpu_seconds, args.memory_mib, args.file_mib, args.timeout) <= 0:
        parser.error("resource limits must be positive")
    try:
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="pyrattle-") as directory:
            return run(
                Path(directory),
                args.trusted_revision,
                args.cat,
                args.cat_sha256,
                result_path=args.result_json,
                cpu_seconds=args.cpu_seconds,
                memory_bytes=args.memory_mib * 1024 * 1024,
                file_bytes=args.file_mib * 1024 * 1024,
                timeout=args.timeout,
                require_network_isolation=args.require_network_isolation,
            )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if args.result_json:
            args.result_json.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            args.result_json.write_text(
                json.dumps(
                    {"passed": [], "failed": [str(exc)], "skipped": []}, sort_keys=True
                )
                + "\n"
            )
            args.result_json.chmod(0o600)
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())

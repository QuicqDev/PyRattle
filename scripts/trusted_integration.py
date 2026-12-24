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
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = Path(importlib.util.find_spec("pyrattl").submodule_search_locations[0])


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


# Run the committed CLI unchanged, collecting unittest events separately from
# human diagnostics. A missing or incomplete event record fails closed.
DRIVER = """
import json, runpy, sys, unittest

sys.path.insert(0, sys.argv.pop(1))
sys.argv.pop(0)
events = {"passed": [], "failed": [], "skipped": []}

class Record(unittest.TextTestResult):
    def addSuccess(self, test):
        events["passed"].append(test.id())
        super().addSuccess(test)

unittest.TextTestRunner.resultclass = Record
original = unittest.TextTestRunner.run
def record(self, suite):
    result = original(self, suite)
    events["skipped"] = [t.id() for t, _ in result.skipped]
    events["failed"] = [t.id() for t, _ in result.errors + result.failures]
    events["ran"] = result.testsRun
    print(json.dumps(events), flush=True)
    return result

unittest.TextTestRunner.run = record
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def command(work: Path, isolated: bool) -> list[str]:
    python = sys.executable
    package = str(PACKAGE_DIR.parent)
    inputs = work
    prefix = []
    if isolated:
        inputs = Path("/input")
        package = "/package"
        python = "/runtime/bin/" + Path(sys.executable).resolve().name
        prefix = [
            "/usr/bin/bwrap",
            "--unshare-all",
            "--new-session",
            "--die-with-parent",
            "--cap-drop",
            "ALL",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--chdir",
            "/tmp",
            "--setenv",
            "LD_LIBRARY_PATH",
            "/runtime/lib",
        ]
        for path in ("/usr", "/bin", "/lib", "/lib64"):
            prefix.extend(["--ro-bind", path, path])
        for source, target in (
            (work, "/input"),
            (Path(sys.base_prefix), "/runtime"),
            (PACKAGE_DIR, "/package/pyrattl"),
        ):
            prefix.extend(["--ro-bind", str(source), target])
        prefix.append("--")
    return [
        *prefix,
        python,
        "-I",
        "-B",
        "-S",
        "-c",
        DRIVER,
        package,
        str(inputs / "run.py"),
        "--required",
        "--cat",
        str(inputs / "cat"),
    ]


def run(work: Path, args: argparse.Namespace, report: dict) -> int:
    env = isolated_environment(work)
    isolated = args.require_network_isolation
    if isolated and not Path("/usr/bin/bwrap").is_file():
        raise ValueError("network isolation requires /usr/bin/bwrap")
    revision = args.trusted_revision
    if git(env, "rev-parse", "HEAD").strip() != revision.encode():
        raise ValueError("HEAD differs from the trusted revision")
    if (
        git(env, "show", f"{revision}:scripts/trusted_integration.py")
        != Path(__file__).read_bytes()
    ):
        raise ValueError("runner differs from the trusted revision")

    (work / "run.py").write_bytes(git(env, "show", f"{revision}:integration/run.py"))
    fixture = work / "cat"
    shutil.copyfile(args.cat, fixture)
    if sha256(fixture) != args.cat_sha256:
        raise ValueError("fixture SHA-256 mismatch")
    fixture.chmod(0o500)
    report["stages"]["input_verification"] = "passed"
    report["stages"]["execution"] = "failed"
    if isolated:
        for key in (
            "HOME",
            "TMPDIR",
            "XDG_CACHE_HOME",
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
        ):
            env[key] = "/tmp"

    limits = [
        "/usr/bin/prlimit",
        f"--cpu={args.cpu_seconds}",
        f"--as={args.memory_mib << 20}",
        f"--fsize={args.file_mib << 20}",
        "--nofile=128",
        "--",
    ]
    with subprocess.Popen(
        [*limits, *command(work, isolated)],
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
        start_new_session=True,
    ) as process:
        try:
            output, _ = process.communicate(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise ValueError("integration suite timed out") from None

    report["exit_status"] = process.returncode
    if not output:
        raise ValueError("no suite results")
    events = json.loads(output)
    report.update(events)
    report["network_isolated"] = isolated
    if (
        not events["ran"]
        or process.returncode
        or events["failed"]
        or events["skipped"]
        or len(events["passed"]) != events["ran"]
    ):
        return 1
    report["stages"]["execution"] = "passed"
    return 0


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
    report = {
        "trusted_revision": args.trusted_revision,
        "fixture_sha256": args.cat_sha256,
        "sandbox": "bubblewrap" if args.require_network_isolation else "none",
        "network_isolated": False,
        "stages": {
            "build": "not_run",
            "input_verification": "failed",
            "execution": "not_run",
        },
        "passed": [],
        "failed": [],
        "skipped": [],
    }
    try:
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="pyrattle-") as directory:
            status = run(Path(directory), args, report)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        report["error"] = str(exc)
        print(exc, file=sys.stderr)
        status = 2
    if args.result_json:
        with tempfile.NamedTemporaryFile(
            mode="w", dir=args.result_json.parent, delete=False
        ) as stream:
            print(json.dumps(report, sort_keys=True), file=stream)
        os.replace(stream.name, args.result_json)
    return status


if __name__ == "__main__":
    sys.exit(main())

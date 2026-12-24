"""Run required integration tests in a disposable, bounded job.

The executable is built and approved by a separate job. This command verifies
those build inputs, stages them read-only, and executes the committed entry
point. It never downloads, compiles, or publishes anything.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import resource
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def isolated_environment(work: Path) -> dict[str, str]:
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1", "NO_PROXY": "*", "no_proxy": "*"}
    for key in ("HOME", "TMPDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        directory = work / key
        directory.mkdir(mode=0o700)
        env[key] = str(directory)
    return env


def git(env: dict[str, str], *args: str) -> bytes:
    return subprocess.check_output(["/usr/bin/git", "--no-replace-objects", *args], cwd=ROOT, env={**env, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}, stdin=subprocess.DEVNULL, timeout=10)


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
        resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    return apply


def _cache_root(path: Path) -> Path:
    if not path.is_absolute():
        raise ValueError("cache directory must be absolute")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    stat = path.stat()
    if stat.st_uid != os.getuid() or stat.st_mode & 0o022:
        raise ValueError("cache directory must be private to the trusted account")
    return path


def run(work: Path, revision: str, cat: Path, digest: str, *, cache_dir: Path | None = None, result_path: Path | None = None, cpu_seconds: int = 30, memory_bytes: int = 512 * 1024 * 1024, file_bytes: int = 16 * 1024 * 1024, timeout: int = 30, require_network_isolation: bool = False) -> int:
    result: dict[str, object] = {"trusted_revision": revision, "fixture_sha256": digest, "stages": {"build": "skipped", "execution": "skipped"}, "passed": [], "failed": [], "skipped": []}
    env = isolated_environment(work)
    if require_network_isolation:
        probe = subprocess.run(["/usr/bin/unshare", "--net", "true"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if probe.returncode:
            raise ValueError("network isolation is unavailable")
    if git(env, "rev-parse", "HEAD").strip() != revision.encode():
        raise ValueError("HEAD differs from the trusted revision")
    if git(env, "show", f"{revision}:scripts/trusted_integration.py") != Path(__file__).read_bytes():
        raise ValueError("runner differs from the trusted revision")
    suite = work / "run.py"
    suite.write_bytes(git(env, "show", f"{revision}:integration/run.py"))
    fixture = work / "cat"
    shutil.copyfile(cat, fixture)
    if sha256(fixture) != digest:
        raise ValueError("fixture SHA-256 mismatch")
    fixture.chmod(0o500)
    key = hashlib.sha256(f"{revision}\0{digest}\0{sha256(suite)}".encode()).hexdigest()
    if cache_dir is not None:
        root = _cache_root(cache_dir)
        manifest = root / f"{key}.json"
        manifest.write_text(json.dumps({"revision": revision, "fixture_sha256": digest, "suite_sha256": sha256(suite)}, sort_keys=True) + "\n")
        manifest.chmod(0o600)
        result["cache_key"] = key
    result["stages"]["build"] = "passed"
    result["passed"].append("build-input-verification")
    completed = subprocess.run([sys.executable, "-I", "-B", str(suite), "--required", "--cat", str(fixture)], check=False, cwd=work, env=env, stdin=subprocess.DEVNULL, timeout=timeout, start_new_session=True, preexec_fn=_limits(cpu_seconds, memory_bytes, file_bytes), capture_output=True, text=True)
    (work / "stdout").write_text(completed.stdout)
    (work / "stderr").write_text(completed.stderr)
    sys.stdout.write(completed.stdout)
    sys.stderr.write(completed.stderr)
    if completed.returncode:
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
    return int(completed.returncode != 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--trusted-revision", required=True)
    parser.add_argument("--cat", required=True, type=Path)
    parser.add_argument("--cat-sha256", required=True)
    parser.add_argument("--cache-dir", type=Path)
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
    if not args.cat.is_absolute() or not args.cat.is_file() or not os.access(args.cat, os.X_OK):
        parser.error("--cat must be an absolute path to an executable file")
    if min(args.cpu_seconds, args.memory_mib, args.file_mib, args.timeout) <= 0:
        parser.error("resource limits must be positive")
    try:
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="pyrattle-") as directory:
            return run(Path(directory), args.trusted_revision, args.cat, args.cat_sha256, cache_dir=args.cache_dir, result_path=args.result_json, cpu_seconds=args.cpu_seconds, memory_bytes=args.memory_mib * 1024 * 1024, file_bytes=args.file_mib * 1024 * 1024, timeout=args.timeout, require_network_isolation=args.require_network_isolation)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if args.result_json:
            args.result_json.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            args.result_json.write_text(json.dumps({"passed": [], "failed": [str(exc)], "skipped": []}, sort_keys=True) + "\n")
            args.result_json.chmod(0o600)
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())

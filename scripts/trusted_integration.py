"""Run required integration tests with a reviewed revision and prebuilt fixture."""

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def isolated_environment(work: Path) -> dict[str, str]:
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}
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


def run(work: Path, revision: str, cat: Path, digest: str) -> int:
    env = isolated_environment(work)
    if git(env, "rev-parse", "HEAD").strip() != revision.encode():
        raise ValueError("HEAD differs from the trusted revision")
    if (
        git(env, "show", f"{revision}:scripts/trusted_integration.py")
        != Path(__file__).read_bytes()
    ):
        raise ValueError("runner differs from the trusted revision")

    # Never execute a working-tree override of the required test suite.
    suite = work / "run.py"
    suite.write_bytes(git(env, "show", f"{revision}:integration/run.py"))
    fixture = work / "cat"
    shutil.copyfile(cat, fixture)
    checksum = hashlib.sha256()
    with fixture.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(chunk)
    if checksum.hexdigest() != digest:
        raise ValueError("fixture SHA-256 mismatch")
    fixture.chmod(0o700)

    result = subprocess.run(
        [sys.executable, "-I", "-B", str(suite), "--required", "--cat", str(fixture)],
        check=False,
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    return int(result.returncode != 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--trusted-revision", required=True, help="approved PyRattle commit"
    )
    parser.add_argument("--cat", required=True, type=Path)
    parser.add_argument("--cat-sha256", required=True)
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
    try:
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="pyrattle-") as directory:
            return run(
                Path(directory), args.trusted_revision, args.cat, args.cat_sha256
            )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())

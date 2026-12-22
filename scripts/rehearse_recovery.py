"""Check a trusted local PyRattle build offline, optionally simulating damage."""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def check_digest(path: Path, expected: str) -> None:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(65536), b""):
            digest.update(block)
    actual = digest.hexdigest()
    if actual != expected:
        raise SystemExit(
            f"HOLD {path.name}: expected {expected}, got {actual}. Installation blocked."
        )
    print(f"Verified {path.name} {actual}", flush=True)


def test_install(directory: Path, wheel: Path, version: str) -> None:
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
    env["PIP_CONFIG_FILE"] = os.devnull
    venv = directory / "test"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def run(interpreter: Path, *args: str) -> None:
        subprocess.run(
            [interpreter, "-I", *args], cwd=directory, env=env, check=True, timeout=120
        )

    run(Path(sys.executable), "-m", "venv", str(venv))
    run(python, "-m", "pip", "install", "--no-index", "--no-deps", str(wheel))
    run(python, "-m", "pip", "check")
    run(
        python,
        "-c",
        "import sys, importlib.metadata as m; sys.exit(m.version('pyrattl') != sys.argv[1])",
        version,
    )
    run(
        python,
        str(Path(__file__).resolve().with_name("check_install.py")),
        "--checkout",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory with wheel and sdist")
    parser.add_argument("version", help="exact stable or rc version")
    parser.add_argument("wheel_sha256")
    parser.add_argument("sdist_sha256")
    parser.add_argument(
        "--damage-wheel",
        action="store_true",
        help="alter a temporary copy (expect HOLD)",
    )
    args = parser.parse_args()
    version: str = args.version
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:rc[0-9]+)?", version):
        parser.error("expected a version like 1.0.0rc1 or 1.0.0")
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp).resolve()
        wheel = directory / f"pyrattl-{version}-py3-none-any.whl"
        sdist = directory / f"pyrattl-{version}.tar.gz"
        for target in (wheel, sdist):
            shutil.copyfile(args.directory / target.name, target)
        if args.damage_wheel:
            with wheel.open("ab") as stream:
                stream.write(b"simulated damage")
        check_digest(sdist, args.sdist_sha256)
        check_digest(wheel, args.wheel_sha256)
        if args.damage_wheel:
            raise SystemExit(
                "Unexpected digest match after damage. Installation blocked."
            )
        test_install(directory, wheel, version)
    print("Offline checks passed. Release approval remains separate.")


if __name__ == "__main__":
    main()

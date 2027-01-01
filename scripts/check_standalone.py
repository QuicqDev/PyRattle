"""Run the synthetic standalone suite in its own disposable CI environment."""

import os
import subprocess
import sys
import tempfile
import venv
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check_report(report: Path) -> None:
    cases = ET.parse(report).findall(".//testcase")
    if any(case.find("skipped") is not None for case in cases):
        raise SystemExit("Standalone tests must run without skips")
    if not any("test_sign" in case.get("classname", "").split(".") for case in cases):
        raise SystemExit("No standalone signing tests ran")


def main() -> None:
    if sys.version_info[:2] != (3, 13):
        raise SystemExit("Run this check with Python 3.13")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory).resolve()
        venv.create(work / "env", with_pip=True)
        python = work / "env" / "bin" / "python"
        subprocess.run(
            [
                python,
                "-I",
                "-m",
                "pip",
                "install",
                "--only-binary=:all:",
                "--require-hashes",
                "-r",
                ".github/standalone-requirements.txt",
            ],
            cwd=ROOT,
            check=True,
        )
        dist = work / "dist"
        subprocess.run(
            [python, "-I", "-m", "hatchling", "build", "-t", "wheel", "-d", dist],
            cwd=ROOT,
            check=True,
        )
        (bridge,) = dist.glob("pyrattl-*.whl")
        subprocess.run(
            [python, "-I", "-m", "pip", "install", "--no-index", "--no-deps", bridge],
            cwd=ROOT,
            check=True,
        )
        report = work / "results.xml"
        env = os.environ.copy()
        for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "PYTHONHOME"):
            env.pop(key, None)
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        subprocess.run(
            [
                python,
                "-I",
                "-m",
                "pytest",
                "-o",
                "pythonpath=.",
                "-p",
                "no:cacheprovider",
                "-q",
                "-rs",
                f"--junitxml={report}",
                "tests/standalone",
            ],
            cwd=ROOT,
            env=env,
            check=True,
        )
        check_report(report)


if __name__ == "__main__":
    main()

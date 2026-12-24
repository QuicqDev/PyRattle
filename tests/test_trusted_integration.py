import hashlib
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(
    sys.platform == "linux"
    and platform.machine() == "x86_64"
    and Path("/usr/bin/git").is_file(),
    "trusted runner needs x86-64 Linux and Git",
)
class TrustedIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.runner = self.root / "scripts/trusted_integration.py"
        self.suite = self.root / "integration/run.py"
        for path in (self.runner, self.suite):
            path.parent.mkdir()
            shutil.copyfile(ROOT / path.relative_to(self.root), path)

        def git(*args: str) -> str:
            return subprocess.check_output(
                [
                    "/usr/bin/git",
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=test@example.invalid",
                    *args,
                ],
                cwd=self.root,
                env={
                    "HOME": str(self.root),
                    "PATH": "/usr/bin:/bin",
                    "GIT_CONFIG_NOSYSTEM": "1",
                },
                text=True,
            ).strip()

        git("init", "-q")
        git("add", "scripts", "integration")
        git("commit", "-qm", "fixture")
        revision = git("rev-parse", "HEAD")
        self.log = self.root / "runs"
        self.cat = self.root / "fake cat"
        self.cat.write_text(f"""#!/bin/sh
set -eu
echo "$PWD" >> {shlex.quote(str(self.log))}
test "$PATH" = /usr/bin:/bin
test "$HOME" = "$PWD/HOME"
test "$TMPDIR" = "$PWD/TMPDIR"
test "$XDG_CACHE_HOME" = "$PWD/XDG_CACHE_HOME"
test -d "$XDG_CACHE_HOME"
test -z "${{TWINE_PASSWORD+x}}${{GITHUB_TOKEN+x}}${{ANTT_CACHE+x}}${{PYTHONPATH+x}}"
exec /bin/cat
""")
        self.cat.chmod(0o700)
        self.args = [
            "--trusted-revision",
            revision,
            "--cat",
            str(self.cat),
            "--cat-sha256",
            hashlib.sha256(self.cat.read_bytes()).hexdigest(),
        ]

    def invoke(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", str(self.runner), *args],
            check=False,
            cwd=self.root,
            env={
                **os.environ,
                "TWINE_PASSWORD": "secret-fixture",
                "GITHUB_TOKEN": "secret-fixture",
                "ANTT_CACHE": str(self.root),
                "PYTHONPATH": str(self.root),
                "GIT_DIR": "/nonexistent",
                "TMPDIR": str(self.root),
            },
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_private_runs_use_committed_suite_and_clean_up(self):
        self.suite.write_text("raise RuntimeError('untrusted override')")
        for _ in range(2):
            result = self.invoke(*self.args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Ran 2 tests", result.stderr)
        lines = self.log.read_text().splitlines()
        self.assertGreaterEqual(len(lines), 4)
        self.assertEqual(len(lines) % 2, 0)
        run_paths = [lines[index] for index in range(0, len(lines), 2)]
        for index in range(0, len(lines), 2):
            self.assertEqual(lines[index], lines[index + 1])
        self.assertEqual(len(run_paths), 2)
        self.assertNotEqual(run_paths[0], run_paths[1])
        for path in run_paths:
            self.assertEqual(Path(path).parent, Path("/tmp"))
            self.assertFalse(Path(path).exists())

    def test_reject_before_execution(self):
        for index, value in (
            (1, "main"),
            (1, "0" * 40),
            (3, self.cat.name),
            (3, str(self.root / "missing")),
            (5, "0" * 64),
        ):
            with self.subTest(value=value):
                args = self.args.copy()
                args[index] = value
                self.assertNotEqual(self.invoke(*args).returncode, 0)
        self.assertNotEqual(self.invoke().returncode, 0)
        self.cat.chmod(0o600)
        self.assertNotEqual(self.invoke(*self.args).returncode, 0)
        self.assertFalse(self.log.exists())

    def test_result_is_machine_readable_and_build_is_not_claimed(self):
        result_path = self.root / "result.json"
        result = self.invoke(*(self.args + ["--result-json", str(result_path)]))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result_path.read_text())
        self.assertEqual(report["stages"], {"build": "not_run", "execution": "passed"})
        self.assertIn("input-verification", report["passed"])
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["skipped"], [])

    def test_network_fixture_runs_inside_networkless_sandbox(self):
        if not Path("/usr/bin/bwrap").is_file():
            self.skipTest("bubblewrap is unavailable")
        self.cat.write_text(
            "#!/bin/sh\n"
            "python3 -c \"import socket; socket.create_connection(('1.1.1.1', 80), 1)\" 2>/dev/null\n"
            "test $? -ne 0\n"
            "exec /bin/cat\n"
        )
        self.cat.chmod(0o700)
        self.args[-1] = hashlib.sha256(self.cat.read_bytes()).hexdigest()
        args = self.args + ["--require-network-isolation"]
        result = self.invoke(*args)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_timeout_kills_descendants_in_process_group(self):
        pid_file = self.root / "child.pid"
        self.cat.write_text(
            f"#!/bin/sh\n(sleep 60) & echo $! > {pid_file}\nexec /bin/cat\n"
        )
        self.cat.chmod(0o700)
        self.args[-1] = hashlib.sha256(self.cat.read_bytes()).hexdigest()
        result = self.invoke(*(self.args + ["--timeout", "1"]))
        self.assertNotEqual(result.returncode, 0)
        child_pid = int(pid_file.read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(child_pid, 0)

    def test_failed_required_suite_fails_runner(self):
        self.cat.write_text("#!/bin/sh\nexit 1\n")
        self.args[-1] = hashlib.sha256(self.cat.read_bytes()).hexdigest()
        result = self.invoke(*self.args)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FAILED", result.stderr)

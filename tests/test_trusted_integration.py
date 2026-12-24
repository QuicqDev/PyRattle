import hashlib
import json
import os
import platform
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def descendant_pids(root_pid: int) -> set[int]:
    pending = [root_pid]
    seen: set[int] = set()
    while pending:
        pid = pending.pop()
        if pid in seen:
            continue
        seen.add(pid)
        try:
            children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
        except (FileNotFoundError, OSError):
            continue
        pending.extend(int(child) for child in children)
    return seen


def process_identity(pid: int) -> tuple[bytes, str] | None:
    try:
        command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[0]
        fields = Path(f"/proc/{pid}/stat").read_text().split()
    except (FileNotFoundError, OSError):
        return None
    if fields[2] == "Z":
        return None
    return command, fields[21]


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

        self.git = git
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
        runs = []
        for _ in range(2):
            self.log.write_text("")
            result = self.invoke(*self.args)
            self.assertEqual(result.returncode, 0, result.stderr)
            lines = self.log.read_text().splitlines()
            self.assertGreaterEqual(len(lines), 2)
            self.assertEqual(lines, [lines[0]] * len(lines))
            self.assertEqual(Path(lines[0]).parent, Path("/tmp"))
            self.assertFalse(Path(lines[0]).exists())
            runs.append(lines)
        self.assertEqual(len(runs[0]), len(runs[1]))
        self.assertNotEqual(runs[0][0], runs[1][0])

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
        self.assertEqual(report["trusted_revision"], self.git("rev-parse", "HEAD"))
        self.assertEqual(
            report["stages"],
            {"build": "not_run", "input_verification": "passed", "execution": "passed"},
        )
        self.assertFalse(report["network_isolated"])
        self.assertEqual(report["sandbox"], "none")
        self.assertGreaterEqual(report["ran"], 2)
        self.assertEqual(len(report["passed"]), report["ran"])
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["skipped"], [])

    def test_skip_count_comes_from_unittest(self):
        self.suite.write_text(
            self.suite.read_text().replace(
                "    def test_json(",
                '    @unittest.skip("skipped skipped")\n    def test_json(',
            )
        )
        self.git("commit", "-qam", "skip one")
        self.args[1] = self.git("rev-parse", "HEAD")
        path = self.root / "result.json"
        result = self.invoke(*self.args, "--result-json", str(path))
        self.assertNotEqual(result.returncode, 0)
        report = json.loads(path.read_text())
        self.assertEqual(report["stages"]["execution"], "failed")
        self.assertEqual(report["skipped"], ["__main__.RattleCatTests.test_json"])
        self.assertTrue(set(report["passed"]).isdisjoint(report["skipped"]))

    def test_network_fixture_runs_inside_networkless_sandbox(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            listener.settimeout(1)
            self.cat.write_text(f"""#!/usr/bin/python3
import errno, socket, sys
with socket.socket() as sock:
    sock.settimeout(1)
    status = sock.connect_ex({listener.getsockname()!r})
    if status != errno.ECONNREFUSED or socket.if_nameindex() != [(1, "lo")]:
        sys.exit(42)
sys.stdout.buffer.write(sys.stdin.buffer.read())
""")
            self.args[-1] = hashlib.sha256(self.cat.read_bytes()).hexdigest()
            control = self.invoke(*self.args)
            self.assertNotEqual(control.returncode, 0)
            listener.accept()[0].close()
            path = self.root / "result.json"
            result = self.invoke(
                *self.args, "--require-network-isolation", "--result-json", str(path)
            )
            if not Path("/usr/bin/bwrap").is_file():
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("network isolation requires", result.stderr)
                self.skipTest("bubblewrap is unavailable")
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(path.read_text())
            self.assertTrue(report["network_isolated"])
            self.assertEqual(report["sandbox"], "bubblewrap")

    @unittest.skipUnless(Path("/usr/bin/bwrap").is_file(), "bubblewrap is unavailable")
    def test_timeout_kills_new_session_in_pid_namespace(self):
        marker = f"detached-{self.root.name}"
        self.cat.write_text(f"""#!/usr/bin/python3
import os, time
if os.fork() == 0:
    os.setsid()
    os.execl("/bin/sleep", "{marker}", "30")
time.sleep(30)
""")
        self.args[-1] = hashlib.sha256(self.cat.read_bytes()).hexdigest()
        marker_identity = None
        marker_pid = None
        try:
            with subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    str(self.runner),
                    *self.args,
                    "--require-network-isolation",
                    "--timeout",
                    "3",
                ],
                stderr=subprocess.PIPE,
            ) as child:
                deadline = time.monotonic() + 5
                marker_pid = None
                while time.monotonic() < deadline:
                    for pid in descendant_pids(child.pid):
                        identity = process_identity(pid)
                        if identity and identity[0] == marker.encode():
                            marker_pid = pid
                            marker_identity = identity
                            break
                    if marker_pid is not None:
                        break
                    time.sleep(0.05)
                else:
                    self.fail("detached fixture did not start")
                _, errors = child.communicate(timeout=6)
                self.assertNotEqual(child.returncode, 0)
                self.assertIn(b"timed out", errors)
                for _ in range(50):
                    if process_identity(marker_pid) != marker_identity:
                        break
                    time.sleep(0.02)
                else:
                    self.fail("detached fixture survived timeout")
        finally:
            if (
                marker_pid is not None
                and process_identity(marker_pid) == marker_identity
            ):
                os.kill(marker_pid, signal.SIGKILL)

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
        for _ in range(50):
            try:
                state = Path(f"/proc/{child_pid}/stat").read_text().split()[2]
            except (FileNotFoundError, OSError):
                break
            if state == "Z":
                break
            time.sleep(0.02)
        else:
            self.fail("process-group descendant survived timeout")

    def test_failed_required_suite_fails_runner(self):
        self.cat.write_text("#!/bin/sh\nexit 1\n")
        self.args[-1] = hashlib.sha256(self.cat.read_bytes()).hexdigest()
        result = self.invoke(*self.args)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FAILED", result.stderr)

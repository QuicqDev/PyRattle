import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pyrattl import run, run_json

FD_DIR = Path("/proc/self/fd")


class ResourceTests(unittest.TestCase):
    def exercise_calls(self) -> None:
        python = (sys.executable, "-I", "-S", "-c")
        self.assertEqual(run(*python, "print('ok')", timeout=5).stdout, "ok\n")
        self.assertEqual(
            run_json(
                sys.executable, [1], "-I", "-S", "-c", "print(input())", timeout=5
            ),
            [1],
        )
        with self.assertRaises(subprocess.CalledProcessError):
            run(*python, "raise SystemExit(1)", input="data", timeout=5)
        with self.assertRaises(subprocess.TimeoutExpired):
            run(*python, "import time; time.sleep(5)", timeout=0.05, check=False)

    @unittest.skipUnless(os.name == "posix", "requires POSIX waitpid")
    def test_repeated_calls_reap_children(self) -> None:
        # Record real children, including those killed before their code runs.
        # Keep them alive so Popen.__del__ cannot mask a missing wait.
        popen = subprocess.Popen
        children: list[subprocess.Popen[str]] = []

        def record_child(*args: Any, **kwargs: Any) -> subprocess.Popen[str]:
            child = popen(*args, **kwargs)
            children.append(child)
            self.addCleanup(child.wait, timeout=5)
            self.addCleanup(child.kill)
            return child

        with patch.object(subprocess, "Popen", record_child):
            for _ in range(5):
                self.exercise_calls()
                self.assertEqual(len(children), 4)
                for child in children:
                    # WNOHANG returns zero for a live child and its PID for a zombie.
                    with self.assertRaises(ChildProcessError, msg=f"PID {child.pid}"):
                        os.waitpid(child.pid, os.WNOHANG)
                children.clear()

    @unittest.skipUnless(os.access(FD_DIR, os.R_OK), "requires /proc/self/fd")
    def test_repeated_calls_close_descriptors(self) -> None:
        self.exercise_calls()  # Warm up lazy imports before measuring.
        baseline = len(os.listdir(FD_DIR))
        for _ in range(5):
            self.exercise_calls()
            self.assertEqual(len(os.listdir(FD_DIR)), baseline)

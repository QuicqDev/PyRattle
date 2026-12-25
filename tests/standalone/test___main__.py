"""Exercise both installed entry points without launching a native program."""

import importlib
import io
import runpy
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

PACKAGE = "pyrattl_word_count"
COMMAND = "pyrattl-word-count"


class WordCountCliTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[2]
        sys.path.insert(0, str(root / "standalone"))
        self.addCleanup(sys.path.pop, 0)
        for name in (PACKAGE, f"{PACKAGE}.api", f"{PACKAGE}.__main__"):
            if name not in sys.modules:
                self.addCleanup(sys.modules.pop, name, None)
        self.package = importlib.import_module(PACKAGE)
        self.assertIs(self.package.count, self.package.api.count)
        counter = patch.object(self.package, "count", autospec=True)
        self.count = counter.start()
        self.addCleanup(counter.stop)

    def invoke(self, route, args):
        self.count.reset_mock()
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = [COMMAND] if route == "direct" else [COMMAND, *args]
        with (
            patch.object(sys, "argv", argv),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            if route == "module":
                with self.assertRaises(SystemExit) as exit_info:
                    runpy.run_module(PACKAGE, run_name="__main__")
                status = exit_info.exception.code
            else:
                main = importlib.import_module(f"{PACKAGE}.__main__").main
                status = main(args)
        return status, stdout.getvalue(), stderr.getvalue()

    def test_literal_text(self):
        for route in ("module", "direct"):
            for args, result in (
                (['snow  "雪" falls'], 3),
                ([""], 0),
                (["--", "--help"], 1),
                (["--", "--"], 1),
            ):
                with self.subTest(route=route, args=args):
                    self.count.return_value = result
                    self.assertEqual(self.invoke(route, args), (0, f"{result}\n", ""))
                    self.count.assert_called_once_with(args[-1])

    def test_usage(self):
        for route in ("module", "direct"):
            for args in ([], ["one", "two"], ["--"], ["--unknown"], ["--", "a", "b"]):
                with self.subTest(route=route, args=args):
                    status, stdout, stderr = self.invoke(route, args)
                    self.assertEqual((status, stdout), (2, ""))
                    self.assertEqual(stderr, "usage: pyrattl-word-count [--] TEXT\n")
                    self.count.assert_not_called()

    def test_execution_failure(self):
        for route in ("module", "direct"):
            for error in (
                self.package.api.resource.IntegrityError("invalid payload"),
                ValueError("invalid text"),
                OSError("launch failed"),
                self.package.api.WordCountError("invalid output"),
                subprocess.TimeoutExpired(["word_count", "private"], 5, output=b"3"),
                subprocess.CalledProcessError(2, ["word_count", "private"]),
            ):
                with self.subTest(route=route, error=error):
                    self.count.side_effect = error
                    status, stdout, stderr = self.invoke(route, ["private"])
                    self.assertEqual((status, stdout), (1, ""))
                    self.assertEqual(
                        stderr, "pyrattl-word-count: failed to count words\n"
                    )
                    self.count.assert_called_once_with("private")

import os
import signal
import subprocess
import unittest
from unittest.mock import patch

from pyrattl.diagnostics import explain_signal


class SignalTests(unittest.TestCase):
    def test_ordinary_exits(self):
        for code in (0, 1, 132, 255):
            with self.subTest(code=code):
                self.assertIsNone(explain_signal(code))

    @patch("pyrattl.diagnostics.os.name", "nt")
    def test_negative_code_outside_posix(self):
        self.assertIsNone(explain_signal(-4))


@unittest.skipUnless(os.name == "posix", "POSIX signal return codes")
class PosixSignalTests(unittest.TestCase):
    def test_sigill_result_and_checked_failure(self):
        code = -signal.SIGILL
        result = subprocess.CompletedProcess(["sensitive"], code, b"", b"sensitive\xff")
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            result.check_returncode()

        for source in (result, caught.exception):
            with self.subTest(source=type(source).__name__):
                message = explain_signal(source.returncode)
                assert message is not None
                self.assertIn("SIGILL", message)
                self.assertIn("CPU features", message)
                self.assertIn("panic", message)
                self.assertIn("stderr", message)
                self.assertNotIn("sensitive", message)
                self.assertEqual(source.returncode, code)
                self.assertEqual(source.stderr, b"sensitive\xff")

    def test_sigtrap(self):
        message = explain_signal(-signal.SIGTRAP)
        assert message is not None
        self.assertIn("SIGTRAP", message)
        self.assertIn("stack overflow can", message)

    def test_other_signal(self):
        self.assertEqual(
            explain_signal(-signal.SIGTERM),
            f"Terminated by SIGTERM (signal {int(signal.SIGTERM)}).",
        )

    def test_unknown_signal(self):
        message = explain_signal(-99999)
        assert message is not None
        self.assertIn("99999", message)
        self.assertIn("unknown", message)

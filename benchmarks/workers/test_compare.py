"""Exercise the experiment with trusted Python children on Linux."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from .compare import persistent

BATCH = (b"first", b"later")


def fixture(source: str, *args: str) -> tuple[str, ...]:
    return (sys.executable, "-I", "-c", source, *args)


@unittest.skipUnless(sys.platform == "linux", "Linux pipe experiment")
class WorkerTests(unittest.TestCase):
    def test_order_and_shutdown(self) -> None:
        command = fixture("""
import sys
for expected in (b"first", b"later"):
    if sys.stdin.buffer.read(5) != expected:
        sys.exit(1)
    sys.stdout.buffer.write(expected)
    sys.stdout.buffer.flush()
if sys.stdin.buffer.read():
    sys.exit(2)
""")
        persistent(BATCH, command)

    def test_effect_before_crash_is_never_replayed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "effects"
            command = fixture(
                """
import sys
frame = sys.stdin.buffer.read(5)
with open(sys.argv[1], "ab") as log:
    log.write(frame)
sys.stdout.buffer.write(frame[:2])
sys.exit(7)
""",
                str(log),
            )
            with self.assertRaises(EOFError):
                persistent(BATCH, command)
            self.assertEqual(log.read_bytes(), b"first")

    def test_bad_reply_or_exit_aborts_batch(self) -> None:
        for output, status, error in (
            (b"wrong", 0, ValueError),
            (b"first!", 0, ValueError),
            (b"first", 1, subprocess.CalledProcessError),
        ):
            with self.subTest(output=output, status=status):
                command = fixture(
                    "import sys; sys.stdin.buffer.read(5); "
                    f"sys.stdout.buffer.write({output!r}); sys.exit({status})"
                )
                with self.assertRaises(error):
                    persistent(BATCH[:1], command)

    def test_stalled_reply_aborts_batch(self) -> None:
        command = fixture("import time; time.sleep(30)")
        with self.assertRaises(TimeoutError):
            persistent(BATCH, command, timeout=0.25)

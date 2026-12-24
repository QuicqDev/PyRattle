"""Exercise run_bytes with trusted Rattle zlib executables."""

import argparse
import os
import random
import subprocess
import sys
import unittest
import zlib
from pathlib import Path

from pyrattl import run_bytes


class RattleZlibTests(unittest.TestCase):
    compress: Path
    decompress: Path

    def test_round_trips(self) -> None:
        # Exceed the CLI's initial 512 KiB input buffer even after compression.
        payloads = {
            "empty": b"",
            "all bytes": bytes(range(256)),
            "multi-buffer": random.Random(67).randbytes(512 * 1024 + 1),
        }
        for name, data in payloads.items():
            with self.subTest(payload=name, encoder="Python"):
                result = run_bytes(
                    self.decompress, input=zlib.compress(data), timeout=10
                )
                self.assertEqual(result.stderr, b"")
                self.assertEqual(result.stdout, data)
            with self.subTest(payload=name, encoder="Rattle"):
                result = run_bytes(self.compress, input=data, timeout=10)
                self.assertEqual(result.stderr, b"")
                decoder = zlib.decompressobj()
                self.assertEqual(decoder.decompress(result.stdout), data)
                self.assertTrue(decoder.eof, "incomplete zlib stream")
                self.assertEqual(decoder.unused_data, b"")

    def test_invalid_stream(self) -> None:
        stream = zlib.compress(b"payload")
        cases = {
            "invalid header": b"\x00\xff",
            "truncated": stream[:-1],
            "bad checksum": stream[:-1] + bytes([stream[-1] ^ 1]),
        }
        for name, invalid in cases.items():
            with self.subTest(stream=name):
                result = run_bytes(
                    self.decompress, input=invalid, timeout=10, check=False
                )
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(result.stderr, b"")
                with self.assertRaises(subprocess.CalledProcessError) as raised:
                    run_bytes(self.decompress, input=invalid, timeout=10)
                self.assertEqual(raised.exception.returncode, 2)
                self.assertEqual(raised.exception.stdout, b"")
                self.assertEqual(raised.exception.stderr, b"")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compress", type=Path, help="absolute path to Rattle compress"
    )
    parser.add_argument(
        "--decompress", type=Path, help="absolute path to Rattle decompress"
    )
    parser.add_argument("--required", action="store_true", help="fail on any skip")
    args = parser.parse_args()

    missing = []
    for flag, path in (
        ("--compress", args.compress),
        ("--decompress", args.decompress),
    ):
        if path is not None and not path.is_absolute():
            parser.error(f"{flag} must be an absolute path")
        if path is None or not path.is_file() or not os.access(path, os.X_OK):
            missing.append(flag)
    if missing:
        reason = f"Supply trusted executable files for {', '.join(missing)}"
        if args.required:
            parser.error(reason)
        unittest.skip(reason)(RattleZlibTests)
    else:
        RattleZlibTests.compress = args.compress
        RattleZlibTests.decompress = args.decompress

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RattleZlibTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.testsRun or (args.required and result.skipped):
        return 1
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    sys.exit(main())

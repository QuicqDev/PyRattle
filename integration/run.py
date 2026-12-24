"""Exercise the installed bridge with a caller-supplied Rattle cat executable."""

import argparse
import json
import os
import sys
import unittest
from pathlib import Path

from pyrattl import run, run_json


class RattleCatTests(unittest.TestCase):
    cat: Path

    def test_text(self) -> None:
        message = (
            "Hello, 雪!\nSecond line\n"
            "non-BMP: 𝄞 🦊\n"
            "embedded\x00NUL\n"
            + ("chunked:0123456789abcdef" * 512)
            + "\n"
        )
        result = run(self.cat, input=message, timeout=5)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, message)

    def test_json(self) -> None:
        payload = {
            "items": ["雪", "𝄞", None, True, 7, "\x00"],
            "empty": "",
            "chunked": "0123456789abcdef" * 512,
        }
        reply = run_json(self.cat, payload, timeout=5, stderr_limit=0)
        # Python container equality alone would accept 1 in place of true.
        self.assertEqual(
            json.dumps(reply, sort_keys=True), json.dumps(payload, sort_keys=True)
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cat", type=Path, help="absolute path to compiled Rattle cat")
    parser.add_argument("--required", action="store_true", help="fail on any skip")
    args = parser.parse_args()

    cat = args.cat
    if cat is not None and not cat.is_absolute():
        parser.error("--cat must be an absolute path")
    if cat is None or not cat.is_file() or not os.access(cat, os.X_OK):
        reason = "supply a trusted executable Rattle cat with --cat"
        if cat is not None:
            reason = f"{cat} is missing or not executable. {reason}"
        if args.required:
            parser.error(reason)
        unittest.skip(reason)(RattleCatTests)
    else:
        RattleCatTests.cat = cat

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RattleCatTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.testsRun or (args.required and result.skipped):
        print(
            "Integration run had zero tests or a required test skipped.",
            file=sys.stderr,
        )
        return 1
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    sys.exit(main())

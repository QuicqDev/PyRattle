"""Replay v1 vectors against the reference or a specified trusted executable."""

import json
import sys
import unittest
from pathlib import Path

from pyrattl import run_bytes, run_json

PROTOCOL = Path(__file__).resolve().parents[1] / "protocol"
COMMAND = (sys.executable, "-I", str(PROTOCOL / "reference.py"))


class ProtocolTests(unittest.TestCase):
    def check_exchange(self, request: bytes, response: bytes, status: int = 0) -> None:
        result = run_bytes(*COMMAND, input=request, timeout=5, check=False)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stdout, response)
        self.assertEqual(result.stderr, b"")

    def test_vectors(self) -> None:
        cases = json.loads((PROTOCOL / "fixtures.json").read_text(encoding="utf-8"))
        self.assertTrue(cases)
        self.assertEqual(len(cases), len({case["name"] for case in cases}))
        for case in cases:
            with self.subTest(name=case["name"]):
                self.check_exchange(
                    case["stdin"].encode(), case["stdout"].encode(), case["exit"]
                )

    def test_wire_limit(self) -> None:
        payload = "é".encode() * 2044
        frame = b'[1,"' + payload + b'"]\r\n'
        self.assertEqual(len(frame), 4096)
        self.check_exchange(frame, b'[1, "ok", 4088]\n')
        self.check_exchange(b'[1,"' + payload + b'x"]\n', b'[1, "ok", 4089]\n')
        for oversized in (b" " + frame, b"\xff" * 4097):
            self.check_exchange(oversized, b'[1, "error", "too_large"]\n')

    def test_invalid_utf8(self) -> None:
        for data in (b"\xc0\x80", b"\xed\xa0\x80", b"\xf0\x9f"):
            with self.subTest(data=data):
                self.check_exchange(
                    b'[1,"' + data + b'"]\n', b'[1, "error", "invalid_request"]\n'
                )

    def test_run_json(self) -> None:
        self.assertEqual(
            run_json(COMMAND[0], [1, "雪🙂"], *COMMAND[1:], timeout=5), [1, "ok", 7]
        )
        self.assertEqual(
            run_json(COMMAND[0], [2, "x"], *COMMAND[1:], timeout=5),
            [1, "error", "invalid_request"],
        )


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--binary":
        COMMAND = (sys.argv[2],)
        del sys.argv[1:]
    unittest.main()

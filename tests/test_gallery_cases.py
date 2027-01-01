import base64
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from io import StringIO
from unittest import TestCase
from unittest.mock import Mock

from pyrattl.gallery_cases import CaseResult, run_cases


def batch(*records):
    return {"version": 1, "cases": list(records)}


BINARY = {
    "id": "binary",
    "mode": "bytes",
    "request": "AP8=",
    "expected": "/wA=",
    "exit": 0,
}
TEXT = {
    "id": "lines",
    "mode": "text",
    "request": "é\r\n",
    "expected": "a\nb\n",
    "exit": 7,
}
JSON = {
    "id": "object",
    "mode": "json",
    "request": '["é"]\n',
    "expected": '{"a":1,"b":[true]}',
    "exit": 0,
}


class GalleryCasesTests(TestCase):
    def test_recorded_cases(self):
        fake = Mock(
            side_effect=[(b"\xff\0", 0), (b"a\rb\r\n", 7), (b'{"b":[true], "a":1}', 0)]
        )
        results = run_cases(batch(BINARY, TEXT, JSON), fake)
        assert [call.args for call in fake.call_args_list] == [
            ("bytes", b"\0\xff"),
            ("text", "é\r\n".encode()),
            ("json", '["é"]\n'.encode()),
        ]
        assert [result.id for result in results] == ["binary", "lines", "object"]
        assert all(result.passed and result.provenance == "fake" for result in results)

    def test_wrong_bytes(self):
        with (
            redirect_stdout(StringIO()) as stdout,
            redirect_stderr(StringIO()) as stderr,
        ):
            fake = Mock(return_value=(b"private\xff\0", 0))
            (result,) = run_cases(batch(BINARY), fake)
            assert not result.passed
            assert asdict(result) == {
                "id": "binary",
                "category": "bytes",
                "provenance": "fake",
            }
        self.assertEqual((stdout.getvalue(), stderr.getvalue()), ("", ""))

    def test_text_preserves_whitespace_and_requires_bounded_utf8(self):
        for index, value in enumerate([b"a\nb", b"a\nb \n", b"\xff", b"x" * 65537]):
            with self.subTest(index=index):
                assert run_cases(batch(TEXT), Mock(return_value=(value, 7))) == [
                    CaseResult("lines", "text")
                ]

    def test_strict_reply(self):
        for index, (expected, actual) in enumerate(
            [
                ("[true]", "[1]"),
                ('{"x":false}', '{"x":0}'),
                ("1", "1.0"),
                ("0.1", "0.10000000000000001"),
                ("[1,2]", "[2,1]"),
                ("null", "null null"),
                ("null", "NaN"),
                ('{"a":1}', '{"a":0,"a":1}'),
            ]
        ):
            with self.subTest(index=index):
                record = dict(JSON, expected=expected)
                assert run_cases(
                    batch(record), Mock(return_value=(actual.encode(), 0))
                ) == [CaseResult("object", "json")]

    def test_exit_precedence_and_fake_failures_do_not_leak(self):
        with (
            redirect_stdout(StringIO()) as stdout,
            redirect_stderr(StringIO()) as stderr,
        ):
            fake = Mock(
                side_effect=[(b"private", 1), RuntimeError("private"), (b"", False)]
            )
            assert run_cases(batch(JSON, BINARY, TEXT), fake) == [
                CaseResult("object", "exit"),
                CaseResult("binary", "runner"),
                CaseResult("lines", "runner"),
            ]
        self.assertEqual((stdout.getvalue(), stderr.getvalue()), ("", ""))

    def test_invalid_later_case_stops_entire_batch(self):
        for index, bad in enumerate(
            [
                dict(BINARY, request="AA==\n"),
                dict(BINARY, expected="AB=="),
                dict(BINARY, request=b"bytes"),
                dict(BINARY, expected=base64.b64encode(bytes(65537)).decode()),
                dict(JSON, expected="Infinity"),
                dict(JSON, request='{"x":0,"x":1}'),
                dict(JSON, request="[" * 65 + "]" * 65),
                dict(JSON, expected=r'"\ud800"'),
                dict(TEXT, request="é" * 32769),
                dict(TEXT, expected="\ud800"),
                dict(TEXT, mode="native"),
                dict(TEXT, id="bad\nid"),
                dict(TEXT, id="first"),
                dict(TEXT, exit=True),
                dict(TEXT, exit=256),
                dict(TEXT, provenance="native"),
                {"id": "missing"},
                None,
            ]
        ):
            with self.subTest(index=index):
                fake = Mock()
                with self.assertRaisesRegex(ValueError, "^invalid gallery batch$"):
                    run_cases(batch(dict(TEXT, id="first"), bad), fake)
                fake.assert_not_called()

    def test_invalid_batch(self):
        for index, invalid in enumerate(
            [
                dict(batch(TEXT), version=True),
                dict(batch(TEXT), version=2),
                dict(batch(TEXT), extra=0),
                {"cases": [TEXT]},
                {"version": 1, "cases": {}},
                batch(*(dict(TEXT, id=str(i)) for i in range(65))),
            ]
        ):
            with self.subTest(index=index):
                fake = Mock()
                with self.assertRaises(ValueError):
                    run_cases(invalid, fake)
                fake.assert_not_called()

    def test_binary_limit_is_inclusive(self):
        data = bytes(65536)
        encoded = base64.b64encode(data).decode()
        record = dict(BINARY, request=encoded, expected=encoded)
        assert run_cases(batch(record), lambda _, request: (request, 0))[0].passed

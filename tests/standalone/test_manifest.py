"""Offline PayloadV1 tests with a synthetic word_count tree."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

# Build tools live outside the installed bridge wheel. Support -I discovery.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from standalone.build.manifest import PayloadV1
finally:
    sys.path.pop(0)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ManifestTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        files = []
        for path, mode, data in (
            ("bin/word_count", 0o755, b"synthetic executable"),
            ("data/café.txt", 0o644, b"two words"),
        ):
            item = root / path
            item.parent.mkdir()
            item.write_bytes(data)
            item.chmod(mode)
            files.append(
                {"path": path, "mode": mode, "sha256": digest(item.read_bytes())}
            )
        self.record: dict[str, Any] = {
            "origin": "fixture",
            "revision": "a" * 40,
            "target": "//examples/word_count:word_count",
            "compiler_sha256": digest(b"stand-in compiler"),
            "libraries": [
                {"path": "core/core.rti", "sha256": digest(b"stand-in core")}
            ],
            "files": files,
            "platform": "linux-x86_64",
            "proof": "skipped",
            "assumptions_sha256": digest(b"synthetic assumptions"),
        }

    def invalid(self, record):
        with self.assertRaises(ValueError):
            PayloadV1.from_json(json.dumps(record))

    def test_deep_json_is_invalid(self):
        depth = 10_000
        with self.assertRaises(ValueError):
            PayloadV1.from_json('{"files":' + "[" * depth + "]" * depth + "}")

    def test_linux_path_identity(self):
        paths = ["data/Café", "data/café", "data/cafe\u0301"]
        self.record["files"] = [dict(self.record["files"][0], path=p) for p in paths]
        payload = PayloadV1.from_json(json.dumps(self.record))
        again = PayloadV1.from_json(payload.canonical_json())
        self.assertEqual([entry.path for entry in again.files], paths)

    def test_canonical_round_trip(self):
        payload = PayloadV1.from_json(json.dumps(self.record, indent=2))
        wire = payload.canonical_json()
        self.assertEqual(
            wire,
            json.dumps(
                self.record, sort_keys=True, ensure_ascii=False, separators=(",", ":")
            ).encode(),
        )
        again = PayloadV1.from_json(wire)
        self.assertEqual(again, payload)
        self.assertEqual(again.canonical_json(), wire)
        self.assertEqual(again.files[0].mode, 0o755)

    def test_fixture_never_authorizes_release(self):
        self.record["proof"] = "passed"
        fixture = PayloadV1.from_json(json.dumps(self.record))
        with self.assertRaisesRegex(ValueError, "fixture"):
            PayloadV1.from_json(fixture.canonical_json()).require_release_origin()
        self.invalid(dict(self.record, origin="Fixture"))
        self.invalid(dict(self.record, release=True))

    def test_duplicate_keys_even_if_escaped(self):
        wire = json.dumps(self.record)
        for key in ("origin", "mode", "path", "sha256"):
            duplicate = f'"{key}":'
            escaped = f'"\\u{ord(key[0]):04x}{key[1:]}":'
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "duplicate"):
                PayloadV1.from_json(
                    wire.replace(duplicate, escaped + "null," + duplicate)
                )

    def test_exact_fields(self):
        for obj in (self.record, self.record["files"][0], self.record["libraries"][0]):
            for key in list(obj):
                value = obj.pop(key)
                self.invalid(self.record)
                obj[key] = value
            obj["unexpected"] = None
            self.invalid(self.record)
            del obj["unexpected"]

    def test_shapes(self):
        for record in (None, [], "fixture", 1):
            self.invalid(record)
        for key in ("files", "libraries"):
            for value in (None, {}, [], [None], ["a"]):
                self.invalid({**self.record, key: value})
        for key in ("target", "proof", "platform"):
            for value in (None, True, " ", "x\n", "\ud800"):
                self.invalid({**self.record, key: value})

    def test_hashes(self):
        for obj, key in (
            (self.record, "compiler_sha256"),
            (self.record, "assumptions_sha256"),
            (self.record["files"][0], "sha256"),
            (self.record["libraries"][0], "sha256"),
            (self.record, "revision"),
        ):
            original = obj[key]
            for value in (
                None,
                42,
                original[:-1],
                original + "0",
                original + "\n",
                "A" * len(original),
                "g" * len(original),
            ):
                obj[key] = value
                self.invalid(self.record)
            obj[key] = original

    def test_paths(self):
        for key in ("files", "libraries"):
            entry = self.record[key][0]
            for path in (
                "",
                ".",
                "..",
                "/root",
                "x/../y",
                "./x",
                "x/.",
                "x//y",
                "x/",
                "C:x",
                "a:b",
                "x\\y",
                "a\x00b",
                "a\nb",
                "x./y",
                None,
            ):
                with self.subTest(key=key, path=path):
                    self.invalid({**self.record, key: [dict(entry, path=path)]})
            child = dict(entry, path=entry["path"] + "/child")
            for entries in ([entry, entry], [child, entry], [entry, child]):
                self.invalid({**self.record, key: entries})

    def test_file_modes(self):
        for mode in (True, 1.0, "0755", None, -1, 0o4755):
            self.record["files"][0]["mode"] = mode
            self.invalid(self.record)

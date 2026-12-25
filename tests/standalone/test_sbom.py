"""Synthetic standalone inventory tests, including isolated wheel discovery."""

import hashlib
import json
import runpy
import unittest
from importlib import import_module
from pathlib import Path

MODULE = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / "standalone/build/sbom.py")
)
emit = MODULE["emit"]
UnmappedBytes = MODULE["UnmappedBytes"]


SCHEMA_BYTES = (Path(__file__).parent / "data/spdx-2.3.json").read_bytes()
SCHEMA = json.loads(SCHEMA_BYTES)
jsonschema = import_module("jsonschema")


class Inventory(unittest.TestCase):
    def setUp(self):
        self.links = {
            "bin/app": {"core.a": b"static", "logo": b"\x00data"},
            "run": {"run": b"wrapper"},
        }
        self.files = {"bin/app": b"linked", "run": b"wrapper"}
        self.locks = {
            "core.a": {"package": "core", "version": "1", "supplier": "Engine"},
            "logo": {"package": "app", "version": "2", "supplier": "Studio"},
            "run": {"package": "app", "version": "2", "supplier": "Studio"},
        }

    def test_offline_schema_and_supplier_paths(self):
        doc = json.loads(json.dumps(emit(self.links, self.locks, self.files)))
        self.assertEqual(
            hashlib.sha256(SCHEMA_BYTES).hexdigest(),
            "239208b7ac287b3cf5d9a9af23f9d69863971102a5e1587a27a398b43490b89b",
        )
        jsonschema.validate(doc, SCHEMA)
        self.assertEqual(doc["spdxVersion"], "SPDX-2.3")
        for package in doc["packages"]:
            self.assertTrue(package["filesAnalyzed"])
            self.assertRegex(
                package["packageVerificationCode"]["packageVerificationCodeValue"],
                "^[a-f0-9]{40}$",
            )
        packages = {p["SPDXID"]: p["supplier"] for p in doc["packages"]}
        files = {f["SPDXID"]: f for f in doc["files"]}
        self.assertEqual(len(packages), 2)
        self.assertEqual(len(files), 5)
        edges = {
            (r["spdxElementId"], r["relationshipType"], r["relatedSpdxElement"])
            for r in doc["relationships"]
        }
        self.assertEqual(len(edges), 8)
        for path, sources in self.links.items():
            (output,) = [
                i
                for i, f in files.items()
                if f["fileName"] == path and (doc["SPDXID"], "DESCRIBES", i) in edges
            ]
            self.check_bytes(files[output], self.files[path])
            for source, data in sources.items():
                (key,) = [
                    i
                    for i, f in files.items()
                    if f["fileName"] == source
                    and (output, "GENERATED_FROM", i) in edges
                ]
                self.check_bytes(files[key], data)
                (owner,) = [p for p in packages if (p, "CONTAINS", key) in edges]
                self.assertEqual(
                    packages[owner], "Organization: " + self.locks[source]["supplier"]
                )

    def check_bytes(self, entry, data):
        self.assertEqual(
            {c["algorithm"]: c["checksumValue"] for c in entry["checksums"]},
            {
                "SHA1": hashlib.sha1(data, usedforsecurity=False).hexdigest(),
                "SHA256": hashlib.sha256(data).hexdigest(),
            },
        )

    def test_schema_rejects_invalid_documents(self):
        doc = emit(self.links, self.locks, self.files)
        for change in ({"spdxVersion": 42}, {"unknowns": []}, {"packages": [{}]}):
            with (
                self.subTest(change=change),
                self.assertRaises(jsonschema.ValidationError),
            ):
                jsonschema.validate(doc | change, SCHEMA)

    def test_empty_or_incomplete_payload(self):
        with self.assertRaisesRegex(UnmappedBytes, "empty payload"):
            emit({}, {}, {})
        self.links["run"] = {}
        with self.assertRaisesRegex(UnmappedBytes, "run: no mapped inputs"):
            emit(self.links, self.locks, self.files)

    def test_order_stability_and_namespace(self):
        first = emit(self.links, self.locks, self.files)
        reordered = {
            k: dict(reversed(v.items())) for k, v in reversed(self.links.items())
        }
        self.assertEqual(
            json.dumps(first),
            json.dumps(
                emit(
                    reordered,
                    dict(reversed(self.locks.items())),
                    dict(reversed(self.files.items())),
                )
            ),
        )
        self.files["bin/app"] += b"!"
        changed = emit(self.links, self.locks, self.files)
        self.assertEqual(first["relationships"], changed["relationships"])
        self.assertNotEqual(first["documentNamespace"], changed["documentNamespace"])

    def test_all_unknowns_block_emission(self):
        del self.locks["core.a"]
        self.locks["logo"]["supplier"] = "NOASSERTION"
        self.files["extra"] = b"?"
        del self.files["run"]
        with self.assertRaises(UnmappedBytes) as error:
            emit(self.links, self.locks, self.files)
        self.assertEqual(
            error.exception.unknowns,
            (
                "core.a: no lock",
                "extra: no mapped inputs",
                "logo: unknown supplier",
                "run: missing packaged file",
            ),
        )

    def test_shared_input_must_have_consistent_bytes(self):
        self.links["run"]["core.a"] = b"static"
        self.assertEqual(len(emit(self.links, self.locks, self.files)["files"]), 5)
        self.links["run"]["core.a"] = b"other"
        with self.assertRaisesRegex(UnmappedBytes, "conflicting input bytes"):
            emit(self.links, self.locks, self.files)

    def test_no_fabricated_checksums(self):
        self.links["run"]["run"] = json.loads("null")
        with self.assertRaisesRegex(UnmappedBytes, "missing input"):
            emit(self.links, self.locks, self.files)

"""Exercise the standalone checker using only synthetic JSON evidence."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_native_record.py"


def manifest():
    inputs = {
        "run_id": "run-1",
        "source_revision": "a" * 40,
        "compiler_sha256": "b" * 64,
        "fixture_sha256": "c" * 64,
        "wheel_sha256": "d" * 64,
    }
    return {
        "version": 1,
        "run_id": "run-1",
        "source": {"run_id": "run-1", "revision": "a" * 40},
        "compiler": {"run_id": "run-1", "sha256": "b" * 64},
        "fixture": {"run_id": "run-1", "sha256": "c" * 64},
        "wheel": {"run_id": "run-1", "sha256": "d" * 64},
        "limits": {
            "cpu_seconds": 5,
            "wall_seconds": 10,
            "memory_bytes": 2**28,
            "disk_bytes": 2**30,
        },
        "results": [
            {**inputs, "test": "cat.text", "outcome": "passed"},
            {**inputs, "test": "cat.json", "outcome": "passed"},
        ],
        "counts": {"total": 2, "passed": 2, "failed": 0, "skipped": 0},
        "skipped": [],
    }


class NativeRecordTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "record.json"
        self.record = manifest()

    def verify(self, error="", *, raw=None):
        self.path.write_text(
            json.dumps(self.record) if raw is None else raw, encoding="utf-8"
        )
        proc = subprocess.run(
            [sys.executable, "-I", "-B", SCRIPT, self.path],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 2 if error else 0, proc.stderr)
        if error:
            self.assertIn(error, proc.stderr)
            self.assertEqual(proc.stdout, "")

    def test_complete(self):
        self.verify()

    def test_missing_fields(self):
        for section, key in (
            ("fixture", "sha256"),
            ("source", "revision"),
            ("limits", "memory_bytes"),
            ("counts", "failed"),
        ):
            with self.subTest(section=section):
                self.record = manifest()
                del self.record[section][key]
                self.verify(f"{section}: missing {key}")
        self.record = manifest()
        del self.record["results"][1]["wheel_sha256"]
        self.verify("missing wheel_sha256")
        del self.record["limits"]
        self.verify("missing limits")

    def test_duplicate_result_even_when_counts_match(self):
        self.record["results"][1]["test"] = "cat.text"
        self.verify("duplicate test result")

    def test_non_object_result(self):
        self.record["results"][1] = None
        self.verify("results[1]: expected an object")

    def test_duplicate_json_field(self):
        self.verify("duplicate JSON field", raw='{"version": 2, "version": 1}')

    def test_other_run(self):
        for section in ("source", "compiler", "fixture", "wheel"):
            with self.subTest(section=section):
                self.record = manifest()
                self.record[section]["run_id"] = "run-2"
                self.verify(f"{section}: run_id mismatch")
        self.record = manifest()
        self.record["results"][1]["run_id"] = "run-2"
        self.verify("run_id mismatch")

    def test_different_inputs_on_second_test(self):
        for key in (
            "source_revision",
            "compiler_sha256",
            "fixture_sha256",
            "wheel_sha256",
        ):
            with self.subTest(key=key):
                self.record = manifest()
                result = self.record["results"][1]
                result[key] = "0" * len(result[key])
                self.verify(f"{key} mismatch")

    def test_invalid_digest_even_when_consistent(self):
        self.record["fixture"]["sha256"] = "x" * 64
        for result in self.record["results"]:
            result["fixture_sha256"] = "x" * 64
        self.verify("invalid sha256")

    def test_counts(self):
        for key in self.record["counts"]:
            with self.subTest(key=key):
                self.record = manifest()
                self.record["counts"][key] += 1
                self.verify(f"counts: {key} mismatch")

    def test_skips_must_match_and_block_acceptance(self):
        self.record["results"][1]["outcome"] = "skipped"
        self.record["counts"].update(passed=1, skipped=1)
        for skipped in ([], ["cat.text"], ["cat.json", "cat.json"]):
            with self.subTest(skipped=skipped):
                self.record["skipped"] = skipped
                self.verify("skipped tests mismatch")
        self.record["skipped"] = ["cat.json"]
        self.verify("failed or skipped tests")

    def test_failed_run(self):
        self.record["results"][0]["outcome"] = "failed"
        self.record["counts"].update(passed=1, failed=1)
        self.verify("failed or skipped tests")

    def test_empty_run(self):
        self.record["results"] = []
        self.record["counts"].update(total=0, passed=0)
        self.verify("nonempty results")

    def test_invalid_values(self):
        self.record["limits"]["cpu_seconds"] = 0
        self.verify("positive integer")
        self.record = manifest()
        self.record["counts"]["failed"] = False
        self.verify("failed mismatch")
        self.record = manifest()
        self.record["version"] = True
        self.verify("version 1")
        self.record["version"] = 2
        self.verify("version 1")

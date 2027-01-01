"""Replay a synthetic build service without running a compiler."""

import json
import sys
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType

from test_chain import APP, CHECK, COPY, DATA, HASH, PLAN, execution

from pyrattl._cache_record import bind_cached_binary
from pyrattl._execution_index import Execution, ExecutionIndex

# Isolated wheel tests omit the checkout from sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from integration.record_actions import InvocationIndex
finally:
    sys.path.pop(0)


def service(*records: Execution) -> bytes:
    return json.dumps(
        {"complete": True, "records": [asdict(r) for r in records]}
    ).encode()


COLD = execution(PLAN)
WARM = replace(
    PLAN,
    invocation="warm",
    validation={**PLAN.validation, "execution_id": "two"},
    producer={**PLAN.producer, "cache_producer": "one"},
)
HIT = execution(WARM, cached=True)


class RecordActionsTests(unittest.TestCase):
    def test_nested_mapping_snapshots(self):
        lengths = dict(PLAN.publication["lengths"])
        publication = MappingProxyType(
            {**PLAN.publication, "lengths": MappingProxyType(lengths)}
        )
        action = replace(COLD.action, publication=publication)
        index = ExecutionIndex(
            trusted_records=iter([HIT, replace(COLD, action=action)]), complete=True
        )
        with self.subTest("execution"):
            self.assertEqual(index.lookup(WARM), "succeeded")
            self.assertEqual(index.lookup(action), "succeeded")
        with self.subTest("service"):
            self.assertEqual(InvocationIndex(service(COLD)).gaps([action]), ())
        lengths.clear()
        self.assertEqual(action.publication["lengths"], {APP: len(DATA)})

    def test_invalid_nested_json(self):
        for value in ({1: "bad"}, object(), float("nan")):
            with self.subTest(value=value), self.assertRaises((TypeError, ValueError)):
                action = replace(COLD.action, scope={**PLAN.scope, "extra": value})
                InvocationIndex(service(COLD)).gaps([action])

    def test_unexpected_envelope_fields(self):
        for field in ("truncated", "error", "other"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                InvocationIndex(
                    json.dumps({**json.loads(service(COLD)), field: True}).encode()
                )

    def test_replay_and_digest_drift(self):
        index = InvocationIndex(service(COLD))
        expected = COLD.action
        self.assertEqual(index.gaps([expected]), ())
        for changed in (
            replace(expected, sha256={APP: "f" * 64}),
            replace(expected, inputs={**expected.inputs, "digest": "a" * 64}),
            replace(expected, configuration={"id": "opt", "digest": "b" * 64}),
            replace(expected, validation={**expected.validation, "flags": ["-x"]}),
        ):
            self.assertEqual(
                index.gaps([changed]), ((expected.identity, "record differs"),)
            )
        self.assertEqual(index.gaps([expected]), ())

    def test_missing_identity_never_populates_index(self):
        index = InvocationIndex(service(COLD))
        for changed in (
            replace(PLAN, workspace="other"),
            replace(PLAN, invocation="other"),
            replace(PLAN, target="//:other"),
            replace(PLAN, configuration={"id": "other"}),
        ):
            self.assertEqual(
                index.gaps([changed]), ((changed.identity, "missing invocation"),)
            )
            self.assertIsNone(index.lookup(changed.identity))

    def test_detached_lookup(self):
        index = InvocationIndex(service(COLD))
        result = index.lookup(PLAN.identity)
        assert result is not None
        result.action.validation["flags"].append("--changed")
        self.assertEqual(index.gaps([COLD.action]), ())
        again = index.lookup(PLAN.identity)
        assert again is not None
        self.assertEqual(again.action.validation["flags"], [])

    def test_cached_replay_uses_recorded_origin(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "app"
            path.write_bytes(DATA)
            index = InvocationIndex(service(HIT, COLD))
            hit = index.lookup(WARM.identity)
            cold = index.lookup(PLAN.identity)
            assert hit is not None and cold is not None

            def bind(*records: Execution):
                return bind_cached_binary(
                    WARM,
                    (CHECK, COPY),
                    workspace=WARM.workspace,
                    invocation=WARM.invocation,
                    installed={APP: path},
                    trusted_records=records,
                    complete=True,
                )

            self.assertEqual(bind(hit, cold), HASH)
            with self.assertRaises(ValueError):
                bind(hit)
            path.write_bytes(b"substituted")
            with self.assertRaises(ValueError):
                bind(hit, cold)

    def test_unproved_is_preserved(self):
        action = replace(
            PLAN,
            producer={"mnemonic": "RattleLink", "output": APP + ".unproved"},
            validation={"execution_id": "link", "result": "unproved"},
        )
        index = InvocationIndex(service(Execution(action, 0, False)))
        self.assertEqual(index.gaps([action]), ())
        self.assertTrue(index.gaps([COLD.action]))

    def test_reject_incomplete_or_ambiguous_service_data(self):
        for data in (
            service(),
            service(COLD, COLD),
            service(
                COLD,
                replace(
                    HIT, action=replace(HIT.action, validation=COLD.action.validation)
                ),
            ),
            service(COLD).replace(b'"complete": true', b'"complete": false'),
            service(COLD).replace(b'"exit_code": 0', b'"exit_code": false'),
            service(COLD).replace(b'"inputs":', b'"missing":'),
            service(COLD).replace(b'"flags":', b'"flags": [], "flags":'),
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                InvocationIndex(data)

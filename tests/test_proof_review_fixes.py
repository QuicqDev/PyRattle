import sys
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import test_proof
from test_chain import execution
from test_verify import _BAZEL

from pyrattl._execution_index import ExecutionIndex
from pyrattl.explain_proof import verdict_hint
from pyrattl.project import CommandResult, Project
from pyrattl.proof import BinaryOutputs, Build, ProofProvenance, proof_report


def test_explicit_unproved_without_chain_is_skipped():
    report = proof_report(
        command=CommandResult(("bazel",), Path.cwd(), 0, b"", b""),
        target="//:app",
        invocation="one",
        requested_mode="unproved",
        allow_unproved=True,
        actual_mode="unproved",
    )
    assert report.verdict == "skipped"


class ReviewRegressionTests(unittest.TestCase):
    def setUp(self):
        fixture = test_proof.CorroboratedProofTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.chain = fixture.chain

    def report(self, **changes):
        f = self.fixture
        kwargs: dict[str, Any] = {
            "command": CommandResult(("bazel", "build", f.target), f.root, 0, b"", b""),
            "target": f.target,
            "invocation": f.invocation,
            "outputs": (f.app,),
            "events": f.events(f.app),
            "actual_mode": "proved",
            "corroboration": self.chain,
        }
        return proof_report(**{**kwargs, **changes})

    def test_repeated_checks_snapshot_evidence(self):
        installed = dict(self.chain.installed)
        action = replace(self.chain.action)
        chain = replace(
            self.chain,
            action=action,
            actions=iter(self.chain.actions),
            installed=installed,
        )
        self.assertEqual(self.report(corroboration=chain).verdict, "verified")
        installed.clear()
        action.publication["outputs"].clear()
        self.assertEqual(self.report(corroboration=chain).verdict, "verified")

    def test_cache_contradiction_cannot_disappear(self):
        chain = replace(self.chain, cache_records=iter([execution(self.chain.action)]))
        for _ in range(2):
            report = self.report(corroboration=chain)
            self.assertEqual(report.verdict, "indeterminate")
            self.assertEqual(verdict_hint(report).id, "proof.review")

    def test_no_contradiction_can_be_overridden(self):
        positive = self.report()
        self.assertEqual(verdict_hint(positive).id, "proof.verified")
        self.assertNotIn("No independent proof verdict available", positive.diagnostics)

        class PretendIndex(ExecutionIndex):
            def lookup(self, plan):
                return "succeeded"

        for changes in (
            {"corroboration": replace(self.chain, execution_index=PretendIndex())},
            {"events": b""},
            {"events": b"broken"},
            {"build_diagnostics": ("invalid",)},
            {"requested_mode": "unproved", "allow_unproved": True},
            {"actual_mode": None},
            {"actual_mode": "unproved"},
            {"inputs_digest": "0" * 64},
            {"configuration_digest": "0" * 64},
            {"upstream_revision": "wrong"},
            {"executable_sha256": "0" * 64},
            {"corroboration": replace(self.chain, reviewed="false")},
            {"corroboration": replace(self.chain, reviewed=1)},
            {
                "corroboration": replace(
                    self.chain,
                    execution_index=SimpleNamespace(lookup=lambda _: "succeeded"),
                )
            },
        ):
            with self.subTest(changes=changes):
                result = self.report(**changes)
                self.assertEqual(result.verdict, "indeterminate")
                self.assertFalse(result.corroborated)
                self.assertIsNone(result.corroboration_scope)
        self.assertEqual(verdict_hint(self.report(events=b"broken")).id, "proof.review")

    def test_cached_hit_needs_consistent_execution_index(self):
        plan = self.chain.action
        origin = replace(
            plan,
            invocation="cold",
            validation={**plan.validation, "execution_id": "cold-id"},
        )
        warm = replace(plan, producer={**plan.producer, "cache_producer": "cold-id"})
        hit, cold = execution(warm, True), execution(origin)

        def cached(*records):
            return replace(
                self.chain,
                action=warm,
                cache_records=(hit, cold),
                cache_complete=True,
                execution_index=ExecutionIndex(trusted_records=records, complete=True),
            )

        reusable = cached(hit, cold)
        positive = self.report(corroboration=reusable)
        self.assertEqual(positive.verdict, "verified")
        self.assertEqual(verdict_hint(positive).id, "proof.verified")
        self.assertEqual(
            self.report(
                corroboration=replace(cached(hit, cold), execution_index=None)
            ).verdict,
            "indeterminate",
        )
        for records in (
            (),
            (cold,),
            (replace(hit, cache_hit=False), cold),
            (replace(hit, exit_code=1), cold),
            (hit, replace(cold, exit_code=1)),
        ):
            with self.subTest(records=records):
                self.assertEqual(
                    self.report(corroboration=cached(*records)).verdict, "indeterminate"
                )

        cold.action.publication["outputs"].clear()
        self.assertEqual(self.report(corroboration=reusable).verdict, "verified")

    def test_lookup_uses_generated_invocation_and_rejects_replay(self):
        f = self.fixture
        root = f.root.resolve()
        bazel = root / "fake-bazel"
        bazel.write_text(f"#!{sys.executable}\n" + _BAZEL)
        bazel.chmod(0o700)
        project = Project(root, bazel=bazel)
        binary = root / "bazel-out/opt/bin/pkg/app"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(f.data)
        binary.chmod(0o700)
        (root / "outputs").write_text("app")

        def outputs(target, invocation):
            build = Build(target, invocation, binary.parents[1], "d" * 64, "c" * 64)
            return BinaryOutputs(
                build, binary, None, None, f.action.sha256[f.app_name], "opt"
            )

        metadata = ProofProvenance(
            binary.parents[1], "d" * 64, "c" * 64, outputs, actual_mode="proved"
        )

        def chain_for(target, invocation):
            action = replace(f.action, target=target, invocation=invocation)
            index = ExecutionIndex(trusted_records=(execution(action),), complete=True)
            return replace(
                self.chain,
                action=action,
                execution_index=index,
                installed={f.app_name: binary},
            )

        lookup = Mock(side_effect=chain_for)
        result = project.check(f.target, provenance=metadata, corroboration=lookup)
        lookup.assert_called_once_with(f.target, result.invocation)
        self.assertEqual(result.verdict, "verified", result.diagnostics)
        self.assertEqual(verdict_hint(result).id, "proof.verified")
        stale = chain_for(f.target, result.invocation)
        for events in (
            result.events.replace(result.invocation.encode(), b"wrong"),
            result.events.replace(b"//pkg:app", b"//pkg:other"),
            result.events.replace(b'"opt"', b'"other"'),
            result.events.replace(
                b'"exitCode":', b'"overallSuccess": false, "exitCode":'
            ),
            result.events.replace(
                b'"success": true', b'"success": true, "failureDetail": {}'
            ),
            result.events.replace(b'"uri":', b'"digest": "' + b"0" * 64 + b'", "uri":'),
            result.events + b"\n" + result.events.splitlines()[-1],
        ):
            with self.subTest(events=events):
                bad_event = self.report(
                    command=result.command,
                    invocation=result.invocation,
                    outputs=result.outputs,
                    corroboration=stale,
                    events=events,
                )
                self.assertEqual(bad_event.verdict, "indeterminate")
                self.assertFalse(bad_event.corroborated)
        for missing in (
            Mock(return_value=None),
            Mock(side_effect=OSError("unavailable")),
        ):
            unavailable = project.check(
                f.target, provenance=metadata, corroboration=missing
            )
            self.assertEqual(unavailable.verdict, "indeterminate")
        replay = project.check(
            f.target, provenance=metadata, corroboration=lambda *_: stale
        )
        self.assertNotEqual(replay.invocation, result.invocation)
        self.assertEqual(replay.verdict, "indeterminate")
        for field, value in (
            ("executable_sha256", "0" * 64),
            ("bazel_configuration_id", "other"),
        ):

            def mismatch(target, invocation, field=field, value=value):
                return replace(outputs(target, invocation), **{field: value})

            bad = project.check(
                f.target,
                provenance=replace(metadata, lookup=mismatch),
                corroboration=lookup,
            )
            self.assertEqual(bad.verdict, "indeterminate")

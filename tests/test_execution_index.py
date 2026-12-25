import unittest
from collections.abc import Iterator
from dataclasses import replace

from pyrattl._actions import ActionRecord, PlannedAction, identify_producer
from pyrattl._execution_index import Execution, ExecutionIndex


class ExecutionIndexTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = ActionRecord(
            workspace="workspace@revision",
            invocation="build-1",
            target="//pkg:app",
            configuration={"id": "opt", "digest": "c" * 64},
            inputs={"digest": "d" * 64, "files": ["main.rt", "dep.rt"]},
            producer={
                "toolchain": "rattle",
                "revision": "rev",
                "rule_version": "v1",
                "action_key": "verdict-key",
                "mnemonic": "RattleVerdict",
                "output": "/bin/app.verdict",
            },
            validation={
                "execution_id": "check-1",
                "command": "rattle verdict",
                "flags": ["--image", "base"],
            },
            publication={
                "outputs": ["/bin/app", "/bin/app.verdict.axioms"],
                "output_group": "default",
                "lengths": {"/bin/app": 10, "/bin/app.verdict.axioms": 12},
                "action_key": "publish-key",
                "executable": "/bin/app",
            },
            sha256={"/bin/app": "a" * 64, "/bin/app.verdict.axioms": "b" * 64},
            scope={"guarantee": "conditional-mir"},
        )
        self.done = replace(
            self.plan,
            validation={
                **self.plan.validation,
                "result": "proved",
                "events": "complete",
            },
        )
        self.record = Execution(self.done, exit_code=0, cache_hit=False)

    def test_plan_is_not_a_completion(self) -> None:
        plan = self.plan
        verdict = PlannedAction(
            "verdict-key",
            "RattleVerdict",
            plan.target,
            "opt",
            ("main.rt", "dep.rt"),
            ("/bin/app.verdict", "/bin/app.verdict.axioms"),
        )
        publish = PlannedAction(
            "publish-key",
            "RattlePublish",
            plan.target,
            "opt",
            ("/bin/app.verdict",),
            ("/bin/app",),
        )
        self.assertEqual(
            identify_producer(
                plan,
                [verdict, publish],
                workspace=plan.workspace,
                invocation=plan.invocation,
            ),
            verdict,
        )
        self.assertEqual(ExecutionIndex().lookup(plan), "unknown")
        self.assertEqual(
            ExecutionIndex(trusted_records=[self.record]).lookup(plan), "unknown"
        )
        self.assertEqual(self.lookup(Execution(plan, 0, False)), "unknown")
        self.assertEqual(self.lookup(self.record), "succeeded")

    def lookup(self, *records: Execution) -> str:
        return ExecutionIndex(trusted_records=records, complete=True).lookup(self.plan)

    def test_incomplete_unproved_and_contradictory_results(self) -> None:
        for result, events, code, expected in (
            ("unproved", "complete", 0, "unknown"),
            ("verified", "complete", 0, "unknown"),
            ("proved", "partial", 0, "unknown"),
            ("proved", "complete", None, "unknown"),
            ("proved", "complete", False, "unknown"),
            ("proved", "complete", 1, "unknown"),
            ("failed", "complete", 0, "unknown"),
            ("failed", "complete", 1, "failed"),
        ):
            with self.subTest(result=result, events=events, code=code):
                action = replace(
                    self.done,
                    validation={
                        **self.plan.validation,
                        "result": result,
                        "events": events,
                    },
                )
                self.assertEqual(self.lookup(Execution(action, code, False)), expected)

    def test_substitutions(self) -> None:
        for action in (
            replace(self.done, workspace="other"),
            replace(self.done, invocation="old"),
            replace(self.done, target="//pkg:other"),
            replace(self.done, configuration={"id": "opt", "digest": "e" * 64}),
            replace(self.done, inputs={**self.done.inputs, "digest": "e" * 64}),
            replace(self.done, inputs={**self.done.inputs, "files": ["main.rt"]}),
            replace(self.done, producer={**self.done.producer, "revision": "old"}),
            replace(
                self.done, validation={**self.done.validation, "execution_id": "other"}
            ),
            replace(
                self.done,
                validation={**self.done.validation, "flags": ["base", "--image"]},
            ),
            replace(self.done, validation={**self.done.validation, "command": "link"}),
            replace(
                self.done,
                publication={**self.done.publication, "outputs": ["/bin/app"]},
            ),
            replace(
                self.done,
                sha256={**self.done.sha256, "/bin/app.verdict.axioms": "e" * 64},
            ),
            replace(self.done, scope={"guarantee": "different"}),
        ):
            with self.subTest(action=action):
                self.assertEqual(self.lookup(Execution(action, 0, False)), "unknown")

    def test_cache_requires_independently_bound_producer(self) -> None:
        self.assertEqual(self.lookup(Execution(self.done, 0, None)), "unknown")
        self.assertEqual(self.lookup(Execution(self.done, 0, True)), "unknown")
        producer = {**self.done.producer, "cache_producer": "worker@prior-build"}
        hit = Execution(replace(self.done, producer=producer), 0, True)
        index = ExecutionIndex(trusted_records=[hit], complete=True)
        self.assertEqual(index.lookup(self.plan), "unknown")
        self.assertEqual(
            index.lookup(replace(self.plan, producer=producer)), "succeeded"
        )

    def test_conflicts_never_depend_on_order(self) -> None:
        for conflict in (
            self.record,
            replace(self.record, exit_code=1),
            Execution(replace(self.done, invocation="other"), 0, False),
            Execution(
                replace(
                    self.done,
                    validation={**self.done.validation, "execution_id": "other"},
                ),
                0,
                False,
            ),
        ):
            self.assertEqual(self.lookup(conflict, self.record), "unknown")
            self.assertEqual(self.lookup(self.record, conflict), "unknown")

    def test_interrupted_log(self) -> None:
        def interrupted() -> Iterator[Execution]:
            yield self.record
            raise OSError("truncated log")

        self.assertEqual(
            ExecutionIndex(trusted_records=interrupted(), complete=True).lookup(
                self.plan
            ),
            "unknown",
        )

    def test_even_matching_records_require_a_check_and_complete_data(self) -> None:
        for plan in (
            replace(
                self.plan, producer={**self.plan.producer, "mnemonic": "RattleLink"}
            ),
            replace(self.plan, inputs={"files": ["main.rt"]}),
            replace(self.plan, configuration={"id": "opt"}),
            replace(self.plan, validation={"command": "rattle verdict", "flags": []}),
            replace(
                self.plan,
                validation={"command": "rattle verdict", "execution_id": "check-1"},
            ),
        ):
            with self.subTest(plan=plan):
                done = replace(
                    plan,
                    validation={
                        **plan.validation,
                        "events": "complete",
                        "result": "proved",
                    },
                )
                index = ExecutionIndex(
                    trusted_records=[Execution(done, 0, False)], complete=True
                )
                self.assertEqual(index.lookup(plan), "unknown")

    def test_distinct_checks_can_share_a_log(self) -> None:
        other = replace(
            self.done,
            target="//pkg:other",
            validation={**self.done.validation, "execution_id": "check-2"},
        )
        self.assertEqual(
            self.lookup(self.record, Execution(other, 0, False)), "succeeded"
        )

    def test_mutating_source_after_replay_cannot_rewrite_evidence(self) -> None:
        flags = ["--image", "base"]
        done = replace(self.done, validation={**self.done.validation, "flags": flags})
        index = ExecutionIndex(
            trusted_records=[Execution(done, 0, False)], complete=True
        )
        flags.clear()
        self.assertEqual(index.lookup(self.plan), "succeeded")
        changed = replace(
            self.plan, validation={**self.plan.validation, "flags": flags}
        )
        self.assertEqual(index.lookup(changed), "unknown")

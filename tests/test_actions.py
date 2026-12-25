import unittest
from dataclasses import replace

from pyrattl._actions import ActionRecord, PlannedAction, identify_producer

BINARY = "bazel-out/opt/bin/pkg/app"
VERDICT = BINARY + ".verdict"
UNPROVED = BINARY + ".unproved"
SIDECAR = VERDICT + ".axioms"
TARGET = "//pkg:app"
CHECK = PlannedAction(
    "check", "RattleVerdict", TARGET, "opt", ("main.rt",), (VERDICT, SIDECAR)
)
LINK = PlannedAction("link", "RattleLink", TARGET, "opt", ("main.o",), (UNPROVED,))
PUBLISH = PlannedAction("copy", "RattlePublish", TARGET, "opt", (VERDICT,), (BINARY,))
PLAN = ActionRecord(
    workspace="workspace@revision",
    invocation="build-1",
    target=TARGET,
    configuration={"id": "opt", "digest": "c" * 64},
    inputs={"digest": "d" * 64},
    producer={
        "action_key": "check",
        "mnemonic": "RattleVerdict",
        "output": VERDICT,
        "toolchain": "rattle",
        "revision": "rev",
        "rule_version": "v1",
    },
    validation={"execution_id": "check-1", "command": "rattle verdict", "flags": []},
    publication={
        "action_key": "copy",
        "executable": BINARY,
        "outputs": [BINARY],
        "output_group": "default",
        "lengths": {BINARY: 10},
    },
    sha256={BINARY: "a" * 64},
    scope={"guarantee": "conditional-mir"},
)


def trace(*actions: PlannedAction, plan: ActionRecord = PLAN) -> PlannedAction:
    return identify_producer(
        plan, actions, workspace="workspace@revision", invocation="build-1"
    )


class ActionTests(unittest.TestCase):
    def test_proved_and_cached_plans_do_not_assert_execution(self) -> None:
        cached = replace(PLAN, producer={**PLAN.producer, "cache_producer": "original"})
        for plan in (PLAN, cached):
            self.assertIs(trace(PUBLISH, LINK, CHECK, plan=plan), CHECK)
            self.assertNotIn("result", plan.validation)

    def test_unused_verdict_does_not_override_unproved_branch(self) -> None:
        copy = replace(PUBLISH, inputs=(UNPROVED,))
        with self.assertRaises(ValueError):
            trace(CHECK, LINK, copy)
        plan = replace(
            PLAN,
            producer={
                **PLAN.producer,
                "action_key": "link",
                "mnemonic": "RattleLink",
                "output": UNPROVED,
            },
            validation={"command": "link"},
            scope={"guarantee": "unknown"},
        )
        self.assertIs(trace(CHECK, LINK, copy, plan=plan), LINK)

    def test_sidecar_must_share_the_binary_producer(self) -> None:
        plan = replace(
            PLAN,
            publication={
                **PLAN.publication,
                "outputs": [BINARY, SIDECAR],
                "lengths": {BINARY: 10, SIDECAR: 2},
            },
            sha256={**PLAN.sha256, SIDECAR: "b" * 64},
        )
        self.assertIs(trace(CHECK, PUBLISH, plan=plan), CHECK)
        with self.assertRaises(ValueError):
            trace(
                replace(CHECK, outputs=(VERDICT,)),
                PUBLISH,
                replace(LINK, outputs=(SIDECAR,)),
                plan=plan,
            )

    def test_conflicting_or_disconnected_graphs(self) -> None:
        for graph in (
            (CHECK,),
            (PUBLISH,),
            (CHECK, PUBLISH, CHECK),
            (CHECK, PUBLISH, PUBLISH),
            (CHECK, PUBLISH, replace(CHECK, action_key="other")),
            (CHECK, PUBLISH, replace(LINK, configuration_id="dbg")),
            (CHECK, replace(PUBLISH, inputs=(SIDECAR,))),
            (CHECK, replace(PUBLISH, inputs=(VERDICT, UNPROVED)), LINK),
            (CHECK, replace(PUBLISH, outputs=("elsewhere/app",))),
            (replace(CHECK, outputs=(SIDECAR, VERDICT)), PUBLISH),
            (replace(CHECK, mnemonic="Other"), PUBLISH),
            (replace(CHECK, action_key="other"), PUBLISH),
        ):
            with self.subTest(graph=graph), self.assertRaises(ValueError):
                trace(*graph)

    def test_both_owners_must_match(self) -> None:
        for node in (CHECK, PUBLISH):
            for changed in (
                replace(node, target="//other:app"),
                replace(node, aspect="aspect"),
                replace(node, configuration_id="dbg"),
            ):
                with self.subTest(node=changed), self.assertRaises(ValueError):
                    trace(changed, PUBLISH if node is CHECK else CHECK)

    def test_replayed_or_substituted_plan(self) -> None:
        for plan in (
            replace(PLAN, workspace="elsewhere"),
            replace(PLAN, invocation="old"),
            replace(
                PLAN, publication={**PLAN.publication, "outputs": [BINARY, BINARY]}
            ),
            replace(PLAN, publication={**PLAN.publication, "output_group": "other"}),
            replace(PLAN, sha256={"elsewhere/app": "a" * 64}),
            replace(PLAN, producer={**PLAN.producer, "output": SIDECAR}),
        ):
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                trace(CHECK, PUBLISH, plan=plan)

    def test_duplicate_keys_even_with_distinct_outputs(self) -> None:
        with self.assertRaises(ValueError):
            trace(CHECK, PUBLISH, replace(LINK, action_key=CHECK.action_key))

    def test_missing_configuration_and_invalid_identity(self) -> None:
        for config in ({"digest": "c" * 64}, {"id": "none"}, {"id": " "}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                trace(CHECK, PUBLISH, plan=replace(PLAN, configuration=config))
        with self.assertRaises(ValueError):
            replace(PLAN, target="//pkg:all")
        with self.assertRaises(ValueError):
            replace(PLAN, sha256={BINARY: "+" + "a" * 63})

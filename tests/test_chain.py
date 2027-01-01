import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl._actions import ActionRecord, PlannedAction
from pyrattl._chain import bind_checked_binary
from pyrattl._execution_index import Execution, ExecutionIndex

APP = "bin/pkg/app"
SOURCE = APP + ".verdict"
LIST = SOURCE + ".axioms"
TARGET = "//pkg:app"
DATA = b"checked"
HASH = sha256(DATA).hexdigest()
DEP = {"dep.rt": "e" * 64}
CHECK = PlannedAction(
    "check", "RattleVerdict", TARGET, "opt", ("main.rt", "dep.rt"), (SOURCE,)
)
COPY = PlannedAction("copy", "RattlePublish", TARGET, "opt", (SOURCE,), (APP,))
PLAN = ActionRecord(
    workspace="repo@revision",
    invocation="build",
    target=TARGET,
    configuration={"id": "opt", "digest": "c" * 64},
    inputs={"files": CHECK.inputs, "digest": "d" * 64, "dependencies": DEP},
    producer={
        "action_key": "check",
        "mnemonic": "RattleVerdict",
        "output": SOURCE,
        "sha256": HASH,
        "revision": "rev",
        "toolchain": "rattle",
        "rule_version": "v1",
    },
    validation={
        "execution_id": "one",
        "command": "rattle verdict",
        "flags": [],
        "required_checks": ["proof", "link"],
        "passed_checks": ["proof", "link"],
        "dependencies_complete": True,
        "checked_dependencies": dict(DEP),
    },
    publication={
        "action_key": "copy",
        "input": SOURCE,
        "input_sha256": HASH,
        "executable": APP,
        "outputs": [APP],
        "lengths": {APP: len(DATA)},
        "output_group": "default",
        "result": "succeeded",
    },
    sha256={APP: HASH},
    scope={"guarantee": "conditional-mir"},
)


def execution(plan: ActionRecord, cached: bool = False) -> Execution:
    done = replace(
        plan, validation={**plan.validation, "events": "complete", "result": "proved"}
    )
    return Execution(done, 0, cached)


class ChainTests(unittest.TestCase):
    def setUp(self) -> None:
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.app = Path(root.name) / "app"
        self.app.write_bytes(DATA)
        self.installed = {APP: self.app}

    def bind(
        self,
        plan: ActionRecord = PLAN,
        *,
        record: Execution | None = None,
        actions: tuple[PlannedAction, ...] = (CHECK, COPY),
    ) -> str:
        index = ExecutionIndex(
            trusted_records=[record or execution(plan)], complete=True
        )
        return bind_checked_binary(
            plan,
            actions,
            index,
            workspace="repo@revision",
            invocation="build",
            installed=self.installed,
        )

    def test_other_action_cannot_hide_sidecar(self):
        other = replace(CHECK, action_key="extra", outputs=(LIST,))
        with self.assertRaisesRegex(ValueError, "sidecar"):
            self.bind(actions=(CHECK, COPY, other))

    def test_proved_and_cached(self) -> None:
        self.assertEqual(self.bind(), HASH)
        with self.assertRaises(ValueError):
            self.bind(record=execution(PLAN, True))
        cached = replace(PLAN, producer={**PLAN.producer, "cache_producer": "origin"})
        self.assertEqual(self.bind(cached, record=execution(cached, True)), HASH)

    def test_installed_substitution_and_missing_file(self) -> None:
        self.app.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Installed"):
            self.bind()
        self.app.unlink()
        with self.assertRaises(ValueError):
            self.bind()

    def test_foreign_outputs(self) -> None:
        path = self.app.with_suffix(".verdict.axioms")
        path.write_bytes(b"axioms")
        self.installed[LIST] = path
        plan = replace(
            PLAN,
            publication={
                **PLAN.publication,
                "outputs": [APP, LIST],
                "lengths": {APP: len(DATA), LIST: 6},
            },
            sha256={APP: HASH, LIST: sha256(b"axioms").hexdigest()},
            validation={**PLAN.validation, "flags": ["--image", "base"]},
        )
        actions = (replace(CHECK, outputs=(SOURCE, LIST)), COPY)
        self.assertEqual(self.bind(plan, actions=actions), HASH)
        self.installed = {APP: path, LIST: self.app}
        with self.assertRaises(ValueError):
            self.bind(plan, actions=actions)

    def test_independent_execution_swaps(self) -> None:
        for other in (
            replace(PLAN, configuration={**PLAN.configuration, "digest": "f" * 64}),
            replace(PLAN, producer={**PLAN.producer, "toolchain": "other"}),
            replace(PLAN, validation={**PLAN.validation, "flags": ["--other"]}),
            replace(PLAN, sha256={APP: "f" * 64}),
        ):
            with (
                self.subTest(other=other),
                self.assertRaisesRegex(ValueError, "execution"),
            ):
                self.bind(record=execution(other))

    def test_copy_boundaries_even_with_matching_index(self) -> None:
        for change in (
            {"input": APP + ".unproved"},
            {"input_sha256": "a" * 64},
            {"result": "failed"},
            {"lengths": {APP: 1}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.bind(replace(PLAN, publication={**PLAN.publication, **change}))
        with self.assertRaises(ValueError):
            self.bind(replace(PLAN, producer={**PLAN.producer, "sha256": "b" * 64}))
        with self.assertRaises(ValueError):
            self.bind(replace(PLAN, sha256={APP: "a" * 64}))

    def test_unused_check_and_missing_graph_input(self) -> None:
        link = PlannedAction(
            "link", "RattleLink", TARGET, "opt", ("main.o",), (APP + ".unproved",)
        )
        with self.assertRaises(ValueError):
            self.bind(actions=(CHECK, link, replace(COPY, inputs=link.outputs)))
        with self.assertRaises(ValueError):
            self.bind(actions=(replace(CHECK, inputs=("main.rt",)), COPY))

    def test_incomplete_validation(self) -> None:
        for change in (
            {"passed_checks": ["proof"]},
            {"required_checks": []},
            {"passed_checks": ["proof", "proof", "link"]},
            {"dependencies_complete": 1},
            {"checked_dependencies": {}},
            {"checked_dependencies": {"dep.rt": "f" * 64}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.bind(replace(PLAN, validation={**PLAN.validation, **change}))
        done = execution(PLAN).action
        for change in ({"events": "partial"}, {"result": "unproved"}):
            with self.assertRaises(ValueError):
                self.bind(
                    record=Execution(
                        replace(done, validation={**done.validation, **change}),
                        0,
                        False,
                    )
                )

    def test_explicit_dependency_inventory(self) -> None:
        inputs = {"files": ["main.rt"], "digest": "a" * 64}
        actions = (replace(CHECK, inputs=("main.rt",)), COPY)
        plan = replace(
            PLAN,
            inputs=inputs,
            validation={**PLAN.validation, "checked_dependencies": {}},
        )
        with self.assertRaises(ValueError):
            self.bind(plan, actions=actions)
        for deps in (DEP, {"main.rt": "invalid"}):
            with self.subTest(deps=deps), self.assertRaises(ValueError):
                self.bind(
                    replace(
                        plan,
                        inputs={**inputs, "dependencies": deps},
                        validation={**plan.validation, "checked_dependencies": deps},
                    ),
                    actions=actions,
                )
        empty = replace(plan, inputs={**inputs, "dependencies": {}})
        self.assertEqual(self.bind(empty, actions=actions), HASH)

    def test_unproved_producer_cannot_bind_identical_bytes(self) -> None:
        source = APP + ".unproved"
        link = replace(CHECK, mnemonic="RattleLink", outputs=(source,))
        plan = replace(
            PLAN,
            producer={**PLAN.producer, "mnemonic": link.mnemonic, "output": source},
            publication={**PLAN.publication, "input": source},
        )
        with self.assertRaisesRegex(ValueError, "execution"):
            self.bind(plan, actions=(link, replace(COPY, inputs=(source,))))

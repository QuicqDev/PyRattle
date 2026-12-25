import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from test_chain import APP, CHECK, COPY, DATA, HASH, PLAN, execution

from pyrattl._actions import ActionRecord, PlannedAction
from pyrattl._cache_record import bind_cached_binary
from pyrattl._execution_index import Execution

ORIGINAL = replace(
    PLAN,
    invocation="cold",
    validation={**PLAN.validation, "execution_id": "original", "flags": ["-a", "-b"]},
)
WARM = replace(
    PLAN,
    producer={**PLAN.producer, "cache_producer": "original"},
    validation={**PLAN.validation, "flags": ["-a", "-b"]},
)
COLD_RUN = execution(ORIGINAL)
HIT = execution(WARM, cached=True)


class CacheRecordTests(unittest.TestCase):
    def setUp(self) -> None:
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.app = Path(root.name) / "app"
        self.app.write_bytes(DATA)

    def bind(
        self,
        plan: ActionRecord = WARM,
        *,
        records: tuple[Execution, ...] = (HIT, COLD_RUN),
        check: PlannedAction = CHECK,
        complete: bool = True,
    ) -> str:
        return bind_cached_binary(
            plan,
            (check, COPY),
            workspace=plan.workspace,
            invocation=plan.invocation,
            installed={APP: self.app},
            trusted_records=records,
            complete=complete,
        )

    def test_warm_hit_and_substituted_file(self) -> None:
        self.assertEqual(self.bind(), HASH)
        self.app.write_bytes(b"swapped")
        with self.assertRaises(ValueError):
            self.bind()

    def test_current_hit_cannot_reuse_changed_action(self) -> None:
        # The new plan, graph and hit agree. Only the cold run exposes replay.
        deps = {"dep.rt": "a" * 64}
        for plan in (
            replace(WARM, workspace="other@revision"),
            replace(WARM, inputs={**WARM.inputs, "digest": "b" * 64}),
            replace(
                WARM,
                inputs={**WARM.inputs, "dependencies": deps},
                validation={**WARM.validation, "checked_dependencies": deps},
            ),
            replace(WARM, validation={**WARM.validation, "flags": ["-b", "-a"]}),
            replace(WARM, validation={**WARM.validation, "command": "other"}),
            replace(WARM, producer={**WARM.producer, "toolchain": "other"}),
            replace(WARM, producer={**WARM.producer, "action_key": "other"}),
            replace(WARM, configuration={"id": "opt", "digest": "e" * 64}),
            replace(WARM, scope={"guarantee": "other"}),
        ):
            check = replace(CHECK, action_key=plan.producer["action_key"])
            with (
                self.subTest(plan=plan),
                self.assertRaisesRegex(ValueError, "Original execution"),
            ):
                self.bind(
                    plan, records=(execution(plan, cached=True), COLD_RUN), check=check
                )

    def test_requires_direct_reference_to_uncached_run(self) -> None:
        missing = replace(WARM, producer=PLAN.producer)
        with self.assertRaises(ValueError):
            self.bind(missing, records=(execution(missing, cached=True), COLD_RUN))

        intermediate = replace(
            ORIGINAL, producer={**ORIGINAL.producer, "cache_producer": "first"}
        )
        first = replace(
            ORIGINAL,
            invocation="first-build",
            validation={**ORIGINAL.validation, "execution_id": "first"},
        )
        with self.assertRaisesRegex(ValueError, "uncached producer"):
            self.bind(
                records=(HIT, execution(intermediate, cached=True), execution(first))
            )

    def test_unverifiable_cache(self) -> None:
        with self.assertRaises(ValueError):
            self.bind(complete=False)
        for records in (
            (),
            (HIT,),
            (COLD_RUN,),
            (HIT, COLD_RUN, COLD_RUN),
            (HIT, HIT, COLD_RUN),
            (replace(HIT, cache_hit=False), COLD_RUN),
            (HIT, replace(COLD_RUN, cache_hit=True)),
            (HIT, replace(COLD_RUN, exit_code=1)),
            (
                HIT,
                execution(
                    replace(
                        ORIGINAL,
                        producer={**ORIGINAL.producer, "mnemonic": "RattleLink"},
                    )
                ),
            ),
            (
                HIT,
                execution(
                    replace(
                        ORIGINAL,
                        validation={**ORIGINAL.validation, "execution_id": "different"},
                    )
                ),
            ),
        ):
            with self.subTest(records=records), self.assertRaises(ValueError):
                self.bind(records=records)

    def test_current_graph_and_log_must_match(self) -> None:
        with self.assertRaises(ValueError):
            self.bind(check=replace(CHECK, action_key="substitute"))
        with self.assertRaises(ValueError):
            self.bind(replace(WARM, invocation="another"))

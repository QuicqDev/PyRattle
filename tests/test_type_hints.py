import inspect
import pkgutil
import unittest
from importlib import import_module
from typing import get_type_hints

import pyrattl


def public_callables(module):
    names = getattr(module, "__all__", None)
    if names is None:
        names = [
            name
            for name, obj in vars(module).items()
            if not name.startswith("_")
            and getattr(obj, "__module__", None) == module.__name__
        ]
    for name in names:
        obj = getattr(module, name)
        if callable(obj):
            yield name, obj
        if not inspect.isclass(obj):
            continue
        for attr, member in vars(obj).items():
            if attr.startswith("_") and attr not in {
                "__init__",
                "__call__",
                "__enter__",
                "__exit__",
            }:
                continue
            if isinstance(member, property):
                member = member.fget
            elif isinstance(member, (classmethod, staticmethod)):
                member = member.__func__
            if callable(member):
                yield f"{name}.{attr}", member


class TypeHintTests(unittest.TestCase):
    def test_public_callables(self) -> None:
        modules = [pyrattl]
        for info in pkgutil.iter_modules(pyrattl.__path__):
            if not info.name.startswith("_"):
                modules.append(import_module(f"pyrattl.{info.name}"))

        for module in modules:
            for name, obj in public_callables(module):
                with self.subTest(module=module.__name__, name=name):
                    get_type_hints(obj)

        from pyrattl.build import BuildResult
        from pyrattl.incremental import IncrementalResult
        from pyrattl.proof import Mode, ProofProvenance, ProofReport
        from pyrattl.testing import TestResult

        project = pyrattl.Project
        self.assertIs(get_type_hints(project.build)["return"], BuildResult)
        self.assertIs(get_type_hints(project.test)["return"], TestResult)
        self.assertIs(
            get_type_hints(project.check_incremental)["return"], IncrementalResult
        )
        check = get_type_hints(project.check)
        self.assertIs(check["return"], ProofReport)
        self.assertEqual(check["requested_mode"], Mode)
        self.assertEqual(check["provenance"], ProofProvenance | None)

"""Opt in with pytest -p pyrattl.pytest_plugin."""

from __future__ import annotations

import argparse
import math
from importlib.util import find_spec
from typing import TYPE_CHECKING, Any
from weakref import WeakSet

if TYPE_CHECKING:
    from pytest import Config, Parser
else:
    Config = Parser = Any

_registered: WeakSet[Parser] = WeakSet()

# Let pytest register available extensions early enough to add their own
# options. An import failure inside an installed extension must propagate.
pytest_plugins = tuple(
    name
    for name in (
        "pyrattl.pytest_project",
        "pyrattl.pytest_outcome",
        "pyrattl.pytest_targets",
        "pyrattl.pytest_assertions",
        "pyrattl.pytest_manifest",
        "pyrattl.pytest_summary",
    )
    if find_spec(name) is not None
)


class _Setting(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        previous = getattr(namespace, self.dest, None)
        if previous is not None and previous != values:
            from pytest import UsageError

            raise UsageError(f"conflicting values for {option_string}")
        setattr(namespace, self.dest, values)


def _timeout(value: str) -> float:
    from pytest import UsageError

    try:
        seconds = float(value)
    except ValueError:
        raise UsageError("--rattle-timeout requires a number") from None
    if not math.isfinite(seconds) or seconds <= 0:
        raise UsageError("--rattle-timeout must be finite and positive")
    return seconds


def pytest_addoption(parser: Parser) -> None:
    if parser in _registered:
        return
    group = parser.getgroup("rattle", "Rattle tests")
    group.addoption("--rattle-root", action=_Setting, help="Rattle workspace root")
    group.addoption("--rattle-bazel", action=_Setting, help="Path to Bazel")
    group.addoption(
        "--rattle-timeout", action=_Setting, type=_timeout, help="Timeout in seconds"
    )
    _registered.add(parser)


def pytest_configure(config: Config) -> None:
    marker = "rattle_test(label): declare a Rattle test target"
    if marker not in config.getini("markers"):
        config.addinivalue_line("markers", marker)

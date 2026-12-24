import subprocess
import sys
import unittest
from pathlib import Path

try:
    import pytest
except ModuleNotFoundError as exc:
    if exc.name != "pytest":
        raise
    raise unittest.SkipTest("optional pytest plugin tests") from exc

pytest_plugins = ("pytester",)
_PLUGIN = ("-p", "pyrattl.pytest_plugin")
_SRC = Path(__file__).resolve().parents[1] / "src"


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTHONPATH", str(_SRC))
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.delenv("PYTEST_PLUGINS", raising=False)


def test_strict_markers_idempotent(pytester):
    pytester.makeconftest("""
        from pyrattl import pytest_plugin

        def pytest_addoption(parser):
            pytest_plugin.pytest_addoption(parser)

        def pytest_configure(config):
            pytest_plugin.pytest_configure(config)
    """)
    pytester.makepyfile("""
        import pytest

        @pytest.mark.rattle_test("//pkg:case")
        def test_settings(pytestconfig):
            markers = pytestconfig.getini("markers")
            assert sum(m.startswith("rattle_test(") for m in markers) == 1
            assert pytestconfig.getoption("--rattle-root") == "/workspace"
            assert pytestconfig.getoption("--rattle-bazel") == "/tools/bazel"
            assert pytestconfig.getoption("--rattle-timeout") == 2.5
    """)
    result = pytester.runpytest_subprocess(
        *_PLUGIN,
        *_PLUGIN,
        "--strict-markers",
        "--rattle-root=/workspace",
        "--rattle-bazel=/tools/bazel",
        "--rattle-timeout=2.5",
        "--rattle-timeout=2.50",
    )
    result.assert_outcomes(passed=1)


def test_opt_in_only(pytester):
    pytester.makepyfile("""
        import sys
        import pyrattl

        def test_plain():
            assert 'pyrattl.pytest_plugin' not in sys.modules
    """)
    pytester.runpytest_subprocess().assert_outcomes(passed=1)
    assert (
        pytester.runpytest_subprocess("--rattle-root=.").ret
        == pytest.ExitCode.USAGE_ERROR
    )
    subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            "import pyrattl, pyrattl.testing, pyrattl.pytest_plugin",
        ],
        check=True,
    )


def test_collection_launches_nothing(pytester):
    pytester.makepyfile("""
        import pytest

        @pytest.mark.rattle_test("//pkg:case")
        def test_case():
            raise AssertionError
    """)
    bazel = pytester.path / "bazel"
    bazel.write_text("#!/bin/sh\ntouch launched\n")
    bazel.chmod(0o755)
    result = pytester.runpytest_subprocess(
        *_PLUGIN,
        "--collect-only",
        "--strict-markers",
        f"--rattle-root={pytester.path}",
        f"--rattle-bazel={bazel}",
    )
    assert result.ret == 0
    assert not (pytester.path / "launched").exists()


@pytest.mark.parametrize(
    "args",
    [
        *(["--rattle-timeout=" + value] for value in ("bad", "nan", "inf", "0", "-1")),
        ["--rattle-timeout=1", "--rattle-timeout=2"],
        ["--rattle-root=a", "--rattle-root=b"],
        ["--rattle-bazel=a", "--rattle-bazel=b"],
    ],
)
def test_invalid_settings_before_collection(pytester, args):
    pytester.makepyfile("""
        from pathlib import Path
        Path("collected").touch()
    """)
    result = pytester.runpytest_subprocess(*_PLUGIN, *args)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert args[0].split("=")[0] in result.stderr.str()
    assert not (pytester.path / "collected").exists()


def test_sibling_loading(pytester, monkeypatch):
    package = pytester.path / "pyrattl"
    package.mkdir()
    (package / "__init__.py").touch()
    plugin = "pytest_plugin.py"
    (package / plugin).write_bytes((_SRC / "pyrattl" / plugin).read_bytes())
    monkeypatch.setenv("PYTHONPATH", str(pytester.path))
    (package / "pytest_unknown.py").write_text("raise AssertionError")
    (package / "pytest_project.py").write_text(
        "def pytest_addoption(parser): parser.addoption('--sibling')"
    )
    pytester.makepyfile("def test_ok(): pass")
    pytester.runpytest_subprocess(*_PLUGIN, "--sibling=yes").assert_outcomes(passed=1)
    (package / "pytest_targets.py").write_text("import missing_rattle_dependency")
    result = pytester.runpytest_subprocess(*_PLUGIN)
    assert result.ret != 0
    assert "missing_rattle_dependency" in result.stderr.str()

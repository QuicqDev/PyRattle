import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

# The standalone probe lives outside the installed bridge wheel.
SOURCE = Path(__file__).resolve().parents[2] / "standalone/runtime/host.py"
spec = spec_from_file_location("host", SOURCE)
assert spec and spec.loader
host = module_from_spec(spec)
spec.loader.exec_module(host)

AUXV = {"AT_PLATFORM": "x86_64"}
FLAGS = frozenset(
    [
        "cmov",
        "cx8",
        "fpu",
        "fxsr",
        "mmx",
        "sse",
        "sse2",
        "syscall",
        "cx16",
        "lahf_lm",
        "popcnt",
        "sse3",
        "sse4_1",
        "sse4_2",
        "ssse3",
        "avx",
        "avx2",
        "bmi1",
        "bmi2",
        "f16c",
        "fma",
        "lzcnt",
        "movbe",
        "osxsave",
        "xsave",
    ]
)


class HostTests(unittest.TestCase):
    def setUp(self):
        launches = patch("subprocess.Popen", side_effect=AssertionError("launch"))
        process = launches.start()
        self.addCleanup(launches.stop)
        self.addCleanup(process.assert_not_called)

    def test_all_cores_supported(self):
        for state in (0b111, 0b11100111):
            self.assertEqual(
                host.probe("Linux", "x86_64", AUXV, [FLAGS, FLAGS | {"extra"}], state),
                (True, []),
            )

    def test_each_required_feature_masked_on_one_core(self):
        for feature in FLAGS:
            with self.subTest(feature=feature):
                cores = [FLAGS, FLAGS - {feature}, FLAGS]
                self.assertEqual(
                    host.probe("linux", "x86_64", AUXV, cores, 7),
                    (False, [f"core 1: missing {feature}"]),
                )

    def test_reports_all_gaps(self):
        cores = [FLAGS - {"bmi2", "avx2"}, FLAGS - {"osxsave"}]
        self.assertEqual(
            host.probe("linux", "x86_64", AUXV, cores, 1),
            (
                False,
                [
                    "core 0: missing avx2, bmi2",
                    "core 1: missing osxsave",
                    "OS has not enabled XMM",
                    "OS has not enabled YMM",
                ],
            ),
        )

    def test_os_must_enable_both_register_sets(self):
        for state, name in ((5, "XMM"), (3, "YMM")):
            self.assertEqual(
                host.probe("linux", "x86_64", AUXV, [FLAGS], state),
                (False, [f"OS has not enabled {name}"]),
            )

    def test_unknown_or_incompatible_records(self):
        valid = {
            "os": "linux",
            "arch": "x86_64",
            "auxv": AUXV,
            "cpu_flags": [FLAGS],
            "xstate": 7,
        }
        for key, values in (
            ("os", ("darwin", "Windows", None)),
            ("arch", ("aarch64", "i686", None)),
            ("auxv", (None, {}, {"AT_PLATFORM": "i686"})),
            ("cpu_flags", (None, [], [set()], [FLAGS, None], [{"avx2"}])),
            ("xstate", (None, True, -1, 2**64 + 7, "7", {})),
        ):
            for value in values:
                with self.subTest(key=key, value=value):
                    supported, reasons = host.probe(**(valid | {key: value}))
                    self.assertFalse(supported)
                    self.assertTrue(reasons)

"""Synthetic isolation policy snapshots. Never start a real container."""

import os
import sys
import unittest
from pathlib import Path
from typing import cast
from unittest.mock import Mock, patch

# The lab is repository tooling, intentionally absent from the installed wheel.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from standalone.lab.isolation import (
        IsolationUnavailable,
        Job,
        Limits,
        Mount,
        Runner,
        plan,
        run,
    )
finally:
    sys.path.pop(0)

BUILD = "sha256:" + "a" * 64
CONSUMER = "sha256:" + "b" * 64
LIMITS: Limits = {
    "cpus": 2,
    "memory_bytes": 512 * 1024**2,
    "disk_bytes": 128 * 1024**2,
    "timeout_seconds": 30,
}


class IsolationTests(unittest.TestCase):
    def test_policy_snapshots(self):
        with patch.dict(os.environ, {"TOKEN": "synthetic", "HTTP_PROXY": "synthetic"}):
            build = plan("build", BUILD, LIMITS)
            install = plan("install", CONSUMER, LIMITS)
        self.assertEqual(build.argv, ("/lab/build", "/input", "/work/dist"))
        self.assertEqual(
            install.argv,
            (
                "/usr/bin/python",
                "-I",
                "-m",
                "pip",
                "install",
                "--no-index",
                "--only-binary=:all:",
                "--target=/work/site",
                "--find-links=/input",
                "pyrattl-standalone==0.1.0rc1",
            ),
        )
        for policy, role, digest, staged in (
            (build, "build", BUILD, Mount("source", "/input", True)),
            (install, "install", CONSUMER, Mount("wheelhouse", "/input", True)),
        ):
            self.assertEqual((policy.role, policy.image_digest), (role, digest))
            self.assertEqual(policy.mounts, (staged, Mount("private", "/work", False)))
            self.assertEqual(policy.user, "10001:10001")
            self.assertTrue(policy.read_only_root)
            self.assertTrue(policy.drop_all_capabilities)
            self.assertTrue(policy.no_new_privileges)
            self.assertEqual(policy.network, "none")
            self.assertEqual(policy.limits, LIMITS)
            self.assertIsNot(policy.limits, LIMITS)
            self.assertEqual(
                policy.env,
                {
                    "HOME": "/work",
                    "TMPDIR": "/work",
                    "XDG_CACHE_HOME": "/work/cache",
                    "PIP_CONFIG_FILE": "/dev/null",
                    "PIP_DISABLE_PIP_VERSION_CHECK": "1",
                    "PIP_NO_INDEX": "1",
                },
            )

    def test_rejects_unknown_inputs_before_start(self):
        runner = Mock(spec=Runner)
        for role, digest in (
            ("shell", BUILD),
            ("install", "latest"),
            ("build", BUILD + "\n"),
        ):
            with self.assertRaises(ValueError):
                run(role, digest, LIMITS, runner=runner)
        for key in LIMITS:
            for value in (0, -1, True, 1.5, "1", None):
                invalid = dict(LIMITS)
                if value is None:
                    del invalid[key]
                else:
                    invalid[key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    run("build", BUILD, cast(Limits, invalid), runner=runner)
        runner.start.assert_not_called()

    def test_unavailable_or_unapproved_image_never_starts(self):
        with self.assertRaises(IsolationUnavailable):
            run("build", BUILD, LIMITS, runner=None)
        runner = Mock(spec=Runner)
        runner.supports.return_value = False
        with self.assertRaises(IsolationUnavailable):
            run("install", BUILD, LIMITS, runner=runner)
        runner.supports.assert_called_once_with(plan("install", BUILD, LIMITS))
        runner.start.assert_not_called()

    def test_start_failure_is_not_retried(self):
        runner = Mock(spec=Runner)
        runner.supports.return_value = True
        runner.start.side_effect = IsolationUnavailable
        with self.assertRaises(IsolationUnavailable):
            run("build", BUILD, LIMITS, runner=runner)
        runner.start.assert_called_once()

    def test_disposes_each_job_even_on_timeout(self):
        runner = Mock(spec=Runner)
        runner.supports.return_value = True
        for role, digest in (("build", BUILD), ("install", CONSUMER)):
            for result in (0, 1, TimeoutError()):
                job = Mock(spec=Job)
                runner.start.return_value = job
                job.wait.side_effect = [result]
                if isinstance(result, TimeoutError):
                    with self.assertRaises(TimeoutError):
                        run(role, digest, LIMITS, runner=runner)
                else:
                    self.assertEqual(run(role, digest, LIMITS, runner=runner), result)
                runner.start.assert_called_with(plan(role, digest, LIMITS))
                job.wait.assert_called_once_with(30)
                job.destroy.assert_called_once_with()

"""Offline staging rehearsal for the isolation rules in docs/live-validation.md.

The manifest describes a previous synthetic run. The proposed job environment
is separate from v1 evidence. No native executable or host credentials are used.
"""

import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock, patch

from test_native_record import manifest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from scripts import check_native_record, trusted_integration
finally:
    sys.path.pop(0)


def preflight(record, approved_revision, work, environment, stage):
    """Only hand approved inputs to the synthetic staging callback."""
    check_native_record.validate(record)
    if record["counts"]["failed"] or record["counts"]["skipped"]:
        raise ValueError("incomplete run")
    if record["source"]["revision"] != approved_revision:
        raise ValueError("unapproved revision")

    cache = work / "XDG_CACHE_HOME"
    if work.is_symlink() or not work.is_dir() or work.stat().st_mode & 0o077:
        raise ValueError("private job directory required")
    if (
        environment.get("XDG_CACHE_HOME") != str(cache)
        or cache.is_symlink()
        or not cache.is_dir()
        or cache.stat().st_mode & 0o077
    ):
        raise ValueError("private cache required")

    # Keep the allowlist independent of the runner that constructs the job.
    expected = {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C.UTF-8",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "NO_PROXY": "*",
        "no_proxy": "*",
    }
    for key in ("HOME", "TMPDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        expected[key] = str(work / key)
    if environment != expected:
        raise ValueError("unexpected job environment")
    stage(record, environment)


@unittest.skipIf(sys.platform == "win32", "requires POSIX cache permissions")
class IsolationPolicyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.work = self.root / "job"
        self.work.mkdir(mode=0o700)
        self.environment = trusted_integration.isolated_environment(self.work)
        self.record = manifest()
        self.stage = Mock()

    def rehearse(self):
        preflight(self.record, "a" * 40, self.work, self.environment, self.stage)

    def blocked(self, reason):
        with self.assertRaisesRegex(ValueError, reason) as error:
            self.rehearse()
        self.stage.assert_not_called()
        self.assertNotIn("synthetic-marker", str(error.exception))

    def test_private_job_stages_once(self):
        self.rehearse()
        self.stage.assert_called_once_with(self.record, self.environment)

    def test_consistent_but_unapproved_revision(self):
        revision = "e" * 40
        self.record["source"]["revision"] = revision
        for result in self.record["results"]:
            result["source_revision"] = revision
        self.blocked("unapproved revision")

    def test_runner_rejects_wrong_head_before_staging(self):
        args = Namespace(
            revision=self.record["source"]["revision"],
            require_network_isolation=False,
            cat=self.root / "fixture",
        )
        job = self.root / "runner"
        job.mkdir(mode=0o700)
        with (
            patch.object(trusted_integration, "git", return_value=b"e" * 40) as git,
            patch.object(trusted_integration.shutil, "copyfile") as copy,
            self.assertRaisesRegex(ValueError, "HEAD differs"),
        ):
            trusted_integration.run(job, args, {})
        git.assert_called_once()
        copy.assert_not_called()
        self.assertFalse((job / "run.py").exists())

    def test_shared_writable_cache(self):
        shared = self.root / "shared"
        shared.mkdir()
        shared.chmod(0o777)
        self.environment["XDG_CACHE_HOME"] = str(shared)
        self.blocked("private cache required")

    def test_replaceable_job_directory(self):
        self.work.chmod(0o777)
        self.blocked("private job directory required")

    def test_private_path_with_shared_permissions(self):
        (self.work / "XDG_CACHE_HOME").chmod(0o770)
        self.blocked("private cache required")

    def test_cache_symlink_to_shared_store(self):
        cache = self.work / "XDG_CACHE_HOME"
        cache.rmdir()
        cache.symlink_to(self.root, target_is_directory=True)
        self.blocked("private cache required")

    def test_injected_credentials(self):
        for name in (
            "GITHUB_TOKEN",
            "TWINE_PASSWORD",
            "SSH_AUTH_SOCK",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
        ):
            with self.subTest(name=name):
                self.environment[name] = "synthetic-marker"
                self.blocked("unexpected job environment")
                del self.environment[name]

    def test_missing_limits(self):
        for key in self.record["limits"].copy():
            with self.subTest(key=key):
                self.record = manifest()
                del self.record["limits"][key]
                self.blocked(f"limits: missing {key}")
        self.record = manifest()
        del self.record["limits"]
        self.blocked("manifest: missing limits")

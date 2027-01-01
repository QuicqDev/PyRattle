"""Exercise the installed wrapper and resource guard without running a binary."""

import hashlib
import importlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pyrattl
from standalone.build.manifest import Library, PayloadFile, PayloadV1
from standalone.runtime import host, linux, resource

ROOT = Path(__file__).resolve().parents[2]


class WordCountTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        package = Path(temp.name) / "_installed_word_count"
        package.mkdir()
        for source in (ROOT / "standalone/pyrattl_word_count").glob("*.py"):
            shutil.copy(source, package)
        sys.path.insert(0, temp.name)
        self.addCleanup(sys.path.pop, 0)
        for name in (package.name, package.name + ".api", package.name + ".__main__"):
            self.addCleanup(sys.modules.pop, name, None)

        self.run_bytes = self.enter_patch(
            patch.object(pyrattl, "run_bytes", autospec=True)
        )
        # Import before installing the manifest or executable.
        with patch.object(resource, "resolve") as resolve:
            self.app = importlib.import_module(package.name)
            resolve.assert_not_called()
            self.run_bytes.assert_not_called()

        self.binary = package / "bin/word_count"
        self.binary.parent.mkdir()
        self.binary.write_bytes(b"inert")
        self.binary.chmod(0o755)
        digest = hashlib.sha256(b"inert").hexdigest()
        manifest = PayloadV1(
            origin="fixture",
            revision="a" * 40,
            target="word_count",
            compiler_sha256=digest,
            libraries=(Library("core.rti", digest),),
            files=(PayloadFile("bin/word_count", digest, 0o755),),
            platform="linux-x86_64",
            proof="skipped",
            assumptions_sha256=digest,
        )
        self.manifest = package / "payload.json"
        self.manifest.write_bytes(manifest.canonical_json())
        self.manifest.chmod(0o644)
        self.snapshot = self.enter_patch(patch.object(linux, "snapshot"))
        self.snapshot.return_value = (
            "linux",
            "x86_64",
            {"AT_PLATFORM": "x86_64"},
            [host.REQUIRED_FEATURES],
            6,
        )

    def enter_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def reply(self, stdout, stderr=b"", status=0):
        self.run_bytes.return_value = subprocess.CompletedProcess(
            [str(self.binary)], status, stdout, stderr
        )

    def test_bridge_is_installed(self):
        package = Path(pyrattl.__file__).resolve().parent
        self.assertNotEqual(package, ROOT / "src" / "pyrattl")
        self.assertTrue((package / "_template" / "README.md").is_file())

    def test_literal_argument(self):
        for text, expected in (("snow  雪 falls", 3), ("", 0), ("--雪 '$HOME'\n*", 3)):
            with self.subTest(text=text):
                self.reply(f"{expected}\n".encode())
                self.assertEqual(self.app.count(text), expected)
                self.run_bytes.assert_called_once_with(
                    self.binary,
                    text,
                    check=False,
                    timeout=5,
                    stdout_limit=21,
                    stderr_limit=0,
                )
                self.run_bytes.reset_mock()

    def test_cli_uses_guarded_api(self):
        command = importlib.import_module(self.app.__name__ + ".__main__")
        self.reply(b"3\n")
        with (
            patch("sys.stdout", new_callable=io.StringIO) as out,
            patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertEqual(command.main(["snow  雪 falls"]), 0)
            self.assertEqual((out.getvalue(), err.getvalue()), ("3\n", ""))
            self.assertEqual(
                self.run_bytes.call_args.args, (self.binary, "snow  雪 falls")
            )
            self.binary.write_bytes(b"changed")
            self.assertEqual(command.main(["snow  雪 falls"]), 1)
            self.assertEqual(out.getvalue(), "3\n")
            self.assertIn("failed", err.getvalue())
            self.run_bytes.assert_called_once()

    def test_invalid_input(self):
        for text in (b"bytes", "a\0b", "\udcff"):
            with self.assertRaises((TypeError, ValueError)):
                self.app.count(text)
        for timeout in (None, True, -1, 0, float("inf"), float("nan")):
            with self.assertRaises((TypeError, ValueError)):
                self.app.count("hello", timeout=timeout)
        self.run_bytes.assert_not_called()

    def test_invalid_output(self):
        for stdout in (
            b"",
            b"3",
            b"-1\n",
            b"+3\n",
            b"03\n",
            b" 3\n",
            b"1_0\n",
            b"3\n4\n",
            b"3\r\n",
            b"\xff\n",
            b"9" * 21 + b"\n",
        ):
            with self.subTest(stdout=stdout):
                self.reply(stdout)
                with self.assertRaises(self.app.api.WordCountError):
                    self.app.count("hello")
        self.reply(b"1\n", stderr=b"!")
        with self.assertRaises(self.app.api.WordCountError):
            self.app.count("hello")

    def test_no_partial_count(self):
        self.run_bytes.return_value = subprocess.CompletedProcess(
            [str(self.binary), "private"], 2, b"1\n", b"diagnostic"
        )
        with self.assertRaises(subprocess.CalledProcessError) as failure:
            self.app.count("private")
        error = failure.exception
        self.assertEqual((error.returncode, error.cmd), (2, "word_count"))
        self.assertIsNone(error.output)
        self.assertIsNone(error.stderr)
        self.assertIsNone(error.__context__)
        self.assertIsNone(error.__cause__)
        command = importlib.import_module(self.app.__name__ + ".__main__")
        with (
            patch("sys.stdout", new_callable=io.StringIO) as out,
            patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertEqual(command.main(["private"]), 1)
            self.assertEqual(out.getvalue(), "")
            self.assertEqual(
                err.getvalue(), "pyrattl-word-count: failed to count words\n"
            )

    def test_timeout_omits_partial_count(self):
        self.run_bytes.side_effect = subprocess.TimeoutExpired(
            ["word_count", "private"], 0.5, output=b"1\n", stderr=b"private"
        )
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            self.app.count("hello", timeout=0.5)
        self.assertIsNone(caught.exception.output)
        self.assertIsNone(caught.exception.stderr)
        self.assertEqual(caught.exception.cmd, "word_count")
        self.assertEqual(caught.exception.timeout, 0.5)
        self.assertIsNone(caught.exception.__cause__)
        self.assertIsNone(caught.exception.__context__)
        self.assertEqual(self.run_bytes.call_args.kwargs["timeout"], 0.5)

    def test_guard_before_launch(self):
        self.snapshot.return_value = ("", "", None, None, None)
        with self.assertRaisesRegex(resource.IntegrityError, "unsupported host"):
            self.app.count("hello")
        self.run_bytes.assert_not_called()

    def test_manifest_must_be_regular_and_local(self):
        moved = self.manifest.rename(self.manifest.with_suffix(".real"))
        self.manifest.symlink_to(moved)
        with self.assertRaises(resource.IntegrityError):
            self.app.count("hello")
        self.manifest.unlink()
        os.mkfifo(self.manifest)
        with self.assertRaises(resource.IntegrityError):
            self.app.count("hello")
        self.run_bytes.assert_not_called()

    def test_tampered_install(self):
        self.binary.write_bytes(b"changed")
        with self.assertRaisesRegex(resource.IntegrityError, "SHA-256"):
            self.app.count("hello")
        self.manifest.write_bytes(b"{}")
        with self.assertRaises(resource.IntegrityError):
            self.app.count("hello")
        self.run_bytes.assert_not_called()

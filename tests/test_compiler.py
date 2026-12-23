import hashlib
import importlib.util
import io
import json
import platform
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import cast
from unittest.mock import patch

from pyrattl import project
from pyrattl.compiler import CompileError, CompileResult, compile_binary

_TOOL = r"""
import json, shutil, struct, sys
from pathlib import Path

Path("log").write_text(json.dumps(sys.argv))
out = Path(sys.argv[sys.argv.index("--output") + 1])
assert out.parent.stat().st_mode & 0o077 == 0
mode = Path("main file.rt").read_text()
sys.stdout.buffer.write(b"build\xff")
sys.stderr.buffer.write(b"versions\xfe\n")
Path(str(out) + ".partial").write_bytes(b"unfinished")
if mode == "missing":
    sys.exit(0)
shutil.copyfile("/bin/echo", out)
if mode == "short":
    out.write_bytes(b"x")
elif mode == "truncated":
    with out.open("r+b") as image:
        image.truncate(out.stat().st_size - 1)
elif mode == "segment":
    with out.open("r+b") as image:
        image.seek(64 + 8)
        image.write(struct.pack("<Q", out.stat().st_size + 1))
elif mode == "entry":
    with out.open("r+b") as image:
        image.seek(24)
        image.write(struct.pack("<Q", 2**64 - 1))
if mode != "plain":
    out.chmod(0o755)
if mode == "incompatible":
    sys.stderr.buffer.write(b"error: incompatible\n  --> main file.rt:2:4\n")
    sys.exit(7)
"""


@unittest.skipUnless(
    sys.platform == "linux" and platform.machine() == "x86_64",
    "Linux x86-64 ELF fixture",
)
class CompilerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.tool = self.root / "custom compiler"
        self.tool.write_text(f"#!{sys.executable} -I\n" + _TOOL)
        self.tool.chmod(0o755)
        self.project = project.Project(self.root, rattle=self.tool.name, timeout=5)
        self.source = self.root / "main file.rt"
        self.source.write_text("success")
        self.output = self.root / "my binary"
        self.log = self.root / "log"
        self.libs = {name: Path(f"{name}.rti") for name in ("core", "os", "std")}
        for interface in self.libs.values():
            for suffix in (".rti", ".rtc", ".rts", ".rtg"):
                (self.root / interface.with_suffix(suffix)).write_bytes(b"prepared")

    def build(
        self,
        name: str = "bank",
        deps: tuple[str, ...] = ("core", "std"),
        expected: dict[str | Path, str] | None = None,
    ) -> CompileResult:
        return compile_binary(
            self.project,
            self.source.name,
            output=self.output.name,
            crate_name=name,
            libraries=self.libs,
            dependencies=deps,
            allow_unproved=True,
            expected_sha256=expected,
        )

    def assert_clean(self) -> None:
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".pyrattl-*")), [])

    def test_build_and_run(self) -> None:
        result = self.build()
        self.assertTrue(result.proofs_skipped)
        self.assertEqual(result.diagnostics[0].raw, b"versions\xfe\n")
        self.assertEqual(result.output, self.output)
        self.assertEqual(result.command.cwd, self.root)
        self.assertEqual(result.command.stdout, b"build\xff")
        staged = Path(result.command.argv[6])
        self.assertEqual(staged.parent.parent, self.root)
        self.assertFalse(staged.parent.exists())
        expected = (
            str(self.tool),
            "build",
            "--unproved",
            "--crate-name",
            "bank",
            "--output",
            str(staged),
            "--library-crates",
            "core,os,std",
            f"core={self.root}/core.rti",
            f"os={self.root}/os.rti",
            f"std={self.root}/std.rti",
            f"bank={self.source},core,std",
        )
        self.assertEqual(result.command.argv, expected)
        self.assertEqual(json.loads(self.log.read_text()), list(expected))
        self.assertEqual(result.program.run("compiled", timeout=5).stdout, "compiled\n")

    def test_opt_in(self) -> None:
        with self.assertRaisesRegex(ValueError, "allow_unproved"):
            compile_binary(
                self.project,
                self.source,
                output=self.output,
                crate_name="bank",
                libraries=self.libs,
                dependencies=("core",),
            )
        with self.assertRaises(ValueError):
            compile_binary(
                self.project,
                self.source,
                output=self.output,
                crate_name="bank",
                libraries=self.libs,
                dependencies=("core",),
                allow_unproved=cast(bool, 1),
            )
        self.assertFalse(self.log.exists())

    def test_explicit_tool_required(self) -> None:
        self.tool.chmod(0o644)
        for tool in (None, "missing", self.tool):
            self.project = project.Project(self.root, rattle=tool)
            with self.subTest(tool=tool), self.assertRaises((ValueError, OSError)):
                self.build()
            self.assert_clean()

    def test_invalid_graph(self) -> None:
        for name in ("--help", "-O3", "x,y", "a=b", "core", "_", "Self", "1x", "é"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.build(name)
        for deps in ((), ("core", "core"), ("unknown",), ("core,std",)):
            with self.subTest(deps=deps), self.assertRaises(ValueError):
                self.build(deps=deps)
        self.libs["--watch"] = self.libs["core"]
        with self.assertRaises(ValueError):
            self.build()
        self.libs.clear()
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.log.exists())

    def test_invalid_files(self) -> None:
        for name in ("missing.rt", "file.rs", "a,b.rt", "a=b.rt"):
            self.source = self.root / name
            if name != "missing.rt":
                self.source.write_text("source")
            with self.subTest(name=name), self.assertRaises((OSError, ValueError)):
                self.build()
        self.source = self.root / "main file.rt"
        for suffix in (".rti", ".rtc", ".rts", ".rtg"):
            path = self.root / ("core" + suffix)
            path.unlink()
            with self.subTest(suffix=suffix), self.assertRaises(FileNotFoundError):
                self.build()
            path.write_bytes(b"")
            with self.assertRaises(ValueError):
                self.build()
            path.write_bytes(b"prepared")
        self.libs["core"] = Path("core.rts")
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.log.exists())

    def test_existing_output(self) -> None:
        self.output.write_bytes(b"old")
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual(self.output.read_bytes(), b"old")
        self.assertFalse(self.log.exists())

    def test_compiler_or_publication_failure(self) -> None:
        for mode, code in (("incompatible", 7), ("missing", 0), ("plain", 0)):
            self.source.write_text(mode)
            with self.subTest(mode=mode), self.assertRaises(CompileError) as caught:
                self.build()
            command = caught.exception.command
            self.assertEqual(command.returncode, code)
            self.assertEqual(command.stdout, b"build\xff")
            diagnostics = caught.exception.diagnostics
            self.assertEqual(b"".join(d.raw for d in diagnostics), command.stderr)
            self.assertEqual(diagnostics[0].raw, b"versions\xfe\n")
            if code:
                self.assertEqual(diagnostics[1].path, "main file.rt")
                self.assertEqual(diagnostics[1].line, 2)
            self.assert_clean()

    def test_invalid_executable_is_never_published(self) -> None:
        for mode in ("short", "truncated", "segment", "entry"):
            self.source.write_text(mode)
            with (
                self.subTest(mode=mode),
                self.assertRaisesRegex(CompileError, "ELF") as caught,
            ):
                self.build()
            self.assertEqual(caught.exception.command.returncode, 0)
            self.assertEqual(caught.exception.command.stderr, b"versions\xfe\n")
            self.assert_clean()

    def test_interruption(self) -> None:
        for error in (KeyboardInterrupt(), subprocess.TimeoutExpired("rattle", 5)):
            with (
                patch.object(self.project, "invoke", side_effect=error),
                self.assertRaises(type(error)),
            ):
                self.build()
            self.assert_clean()

    def test_expected_digests(self) -> None:
        paths = [
            self.source,
            self.tool,
            *(Path("core" + suffix) for suffix in (".rti", ".rtc", ".rts", ".rtg")),
        ]
        expected: dict[str | Path, str] = {
            self.source: hashlib.sha256(b"success").hexdigest(),
            self.tool: hashlib.sha256(
                (f"#!{sys.executable} -I\n" + _TOOL).encode()
            ).hexdigest(),
            **{path: hashlib.sha256(b"prepared").hexdigest() for path in paths[2:]},
        }
        for path in paths:
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(ValueError, "mismatch"),
            ):
                self.build(expected={**expected, path: "0" * 64})
        for name, digest in (("unused", "0" * 64), ("core.rti", "x" * 64)):
            with self.assertRaises(ValueError):
                self.build(expected={name: digest})
        self.assertFalse(self.log.exists())
        self.assert_clean()
        self.assertTrue(self.build(expected=expected).proofs_skipped)

    def test_bank_harness(self) -> None:
        script = Path(__file__).resolve().parents[1] / "integration/compiler_run.py"
        spec = importlib.util.spec_from_file_location("compiler_run", script)
        assert spec is not None and spec.loader is not None
        harness = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(harness)
        bank = self.root / "tests/first_programs/bank/src/main.rt"
        bank.parent.mkdir(parents=True)
        bank.write_bytes(b"fixture")
        names = "core,os,access,heap,global,alloc,std"
        for name in names.split(","):
            directory = self.root / "libs" / name
            directory.mkdir(parents=True)
            for suffix in (".rti", ".rtc", ".rts", ".rtg"):
                (directory / (name + suffix)).write_bytes(b"prepared")
        args = [
            str(script),
            "--root",
            str(self.root),
            "--compiler",
            self.tool.name,
            "--library-dir",
            "libs",
            "--sha256",
            "libs/std/std.rtg",
            hashlib.sha256(b"prepared").hexdigest(),
        ]
        with (
            patch.object(sys, "argv", args),
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as missing,
        ):
            harness.main()
        self.assertEqual(missing.exception.code, 2)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        args.extend(["--allow-unproved", "--scratch-dir", scratch.name])
        std = self.root / "libs/std"
        (std / "std.rts").rename(std / "std.rto")
        (std / "std.rts").symlink_to("std.rto")
        with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as report:
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                harness.main()
            self.assertFalse(self.log.exists())
            vars(harness)["_SOURCE_SHA256"] = hashlib.sha256(b"fixture").hexdigest()
            before = set(self.root.iterdir())
            with self.assertRaisesRegex(RuntimeError, "Unexpected bank result"):
                harness.main()
            # The fake compiler produces /bin/echo, which writes one newline.
            vars(harness)["_EXPECTED"] = b"\n"
            self.assertEqual(harness.main(), 0)
        self.assertIn("proofs skipped", report.getvalue())
        command = json.loads(self.log.read_text())
        self.assertEqual(command[1:5], ["build", "--unproved", "--crate-name", "bank"])
        self.assertEqual(Path(command[6]).parents[2], Path(scratch.name).resolve())
        self.assertEqual(list(Path(scratch.name).iterdir()), [])
        self.assertEqual(command[8], names)
        self.assertEqual(command[-1], f"bank={bank},core,std")
        self.assertEqual(set(self.root.iterdir()), before | {self.log})

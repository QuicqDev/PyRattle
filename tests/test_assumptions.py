import os
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pyrattl._assumptions import BinaryOutputs, Build, collect

# Synthetic text following compiler/cli/rattle/src/axioms.rt.
LOGIC = (
    "this verdict is conditional: its proofs may use these axioms\n\nPrim.Axiom.lem\n"
)
FOREIGN = (
    "this verdict is conditional: the program's MIR keeps `main`'s contract "
    "if these axioms hold\n\n"
    "axiom app::ffi::read, of the symbol `read`\n"
    "    example contract\n    continuation\n\n"
    "Each also says that what it gives is valid at its type, and that it doesn't exit unless it is unconfined.\n"
    "No theorem covers the executable. It also trusts the backend, the link, libc and all other code in the image.\n"
)


class AssumptionsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.build = Build("//pkg:app.v1", "first", self.root)
        self.binary = self.root / "pkg/app.v1"
        self.binary.parent.mkdir()
        self.source = self.root / "pkg/app.v1.verdict.axioms"

    def outputs(self, data: bytes) -> BinaryOutputs:
        self.source.write_bytes(data)
        return BinaryOutputs(
            self.build, self.binary, self.source, sha256(data).hexdigest()
        )

    def test_fresh_and_cached_content(self):
        for text, scope in (
            (FOREIGN, "conditional-mir"),
            (FOREIGN + "\n" + LOGIC, "conditional-mir"),
            (LOGIC, "unknown"),
            ("", "unknown"),
            (" \n", "unknown"),
        ):
            with self.subTest(text=text):
                outputs = self.outputs(text.encode())
                fresh = collect(self.build, outputs)
                self.assertEqual(fresh.status, "present" if text else "empty")
                self.assertEqual(fresh.assumptions, text)
                self.assertEqual(fresh.scope, scope)
                self.assertEqual(fresh.digest, outputs.sidecar_sha256)
                self.assertEqual(fresh.source, self.source)
                os.utime(self.source, (1, 1))
                cached = replace(self.build, invocation="second")
                self.assertEqual(
                    collect(cached, replace(outputs, build=cached)),
                    replace(fresh, build=cached),
                )
                self.assertEqual(collect(cached, outputs).status, "stale")

    def test_undeclared_sibling_ignored_even_on_cache_hit(self):
        self.outputs(FOREIGN.encode())
        for invocation in ("first", "second"):
            build = replace(self.build, invocation=invocation)
            result = collect(build, BinaryOutputs(build, self.binary, None, None))
            self.assertEqual(result.status, "missing")
            self.assertIsNone(result.assumptions)
            self.assertEqual(result.scope, "unknown")

    def test_binding_before_read(self):
        outputs = self.outputs(FOREIGN.encode())
        with patch.object(Path, "read_bytes", side_effect=AssertionError):
            for other in (
                replace(outputs, build=replace(self.build, target="//other:app.v1")),
                replace(outputs, build=replace(self.build, bin_root=self.root / "opt")),
                replace(outputs, executable=self.root / "app.v1"),
                replace(outputs, sidecar=self.root / self.source.name),
                replace(outputs, sidecar=self.source.with_name("other.verdict.axioms")),
            ):
                self.assertEqual(collect(self.build, other).status, "stale")
            for unknown in (None, replace(outputs, sidecar_sha256=None)):
                self.assertEqual(collect(self.build, unknown).status, "unbound")

    def test_changed_missing_and_unreadable(self):
        outputs = self.outputs(FOREIGN.encode())
        self.source.write_bytes(b"")
        self.assertEqual(collect(self.build, outputs).status, "stale")
        self.source.unlink()
        self.assertEqual(collect(self.build, outputs).status, "missing")
        outputs = self.outputs(b"\xff")
        self.assertEqual(collect(self.build, outputs).status, "unreadable")
        with patch.object(Path, "read_bytes", side_effect=PermissionError):
            self.assertEqual(collect(self.build, outputs).status, "unreadable")
        self.source.unlink()
        self.source.mkdir()
        self.assertEqual(collect(self.build, outputs).status, "unreadable")

    def test_aliased_sidecar_is_unreadable(self) -> None:
        outputs = self.outputs(FOREIGN.encode())
        os.link(self.source, self.root / "alias")
        evidence = collect(self.build, outputs)
        self.assertEqual(evidence.status, "unreadable")
        self.assertIsNone(evidence.assumptions)

    def test_explicit_build_identity(self):
        self.assertEqual(
            replace(self.build, target="//:app").executable(), self.root / "app"
        )
        for invalid in (
            replace(self.build, invocation=""),
            replace(self.build, bin_root=Path("relative")),
            replace(self.build, target="//pkg:../app"),
            replace(self.build, target="//pkg:/app"),
            replace(self.build, target=":app"),
        ):
            with self.assertRaises(ValueError):
                collect(invalid, None)

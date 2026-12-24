"""Exercise the external acceptance CLI with child processes and a real workspace."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

RUNNER = Path(__file__).resolve().parents[1] / "integration/project_acceptance.py"

TOOL = r"""
import json
import sys
import uuid
from pathlib import Path

def option(name):
    return next((a.split("=",1)[1] for a in sys.argv if a.startswith(name+"=")), None)

mode = Path(sys.argv[0]).with_name("mode").read_text()
source = Path("invalid/src/main.rt")
assert source.read_text().startswith("struct Point { x u8 }")
assert Path(".bazelversion").read_text().strip() == "9.3.1"
assert "local_path_override" in Path("MODULE.bazel").read_text()
sys.stdout.buffer.write(b"verified\xff\n")
sys.stderr.buffer.write(b"prefix\xfe\n")

def syntax(path):
    column = 19 if mode == "wrong-column" and path.is_absolute() else 18
    sys.stderr.buffer.write(f"error: expected `:`\n --> {path}:1:{column}\n".encode()+b"tail\x80\n")

if Path(sys.argv[0]).name == "rattle":
    assert sys.argv[1:3] == ["build", "--unproved"]
    assert sys.argv[-1] == f"invalid={source.absolute()},core,std"
    syntax(source.absolute())
    sys.exit(124 if mode == "interrupted-compiler" else 1)

command, label = sys.argv[1], sys.argv[-1]
invocation = option("--invocation_id")
assert uuid.UUID(invocation).version == 4
if command == "test" and mode == "stale-test":
    invocation = str(uuid.uuid4())
config = {"id":"k8"}
target = {"label":label, "configuration":config}
status = 0
events = []
def event(key, identity, payload, data):
    events.append({"id":{key:identity},payload:data})

if label == "//proof:claim" and mode=="stale":
    invocation = str(uuid.uuid4())
event("started", {}, "started", {"command":command, "uuid":invocation})
if command=="test":
    assert label == "//native:checks"
    assert "-> u8 { 1 }" in Path("native/src/lib.rt").read_text()
    status = 3
    if mode!="unrelated-test":
        print("FAILED  sample::deliberate_failure: returned an error")
    event("targetCompleted",target,"completed",{"success":True})
    attempt = "NO_STATUS" if mode=="skipped-test" else "FAILED"
    details = {"status":attempt}
    if mode == "cached-local":
        details["cachedLocally"] = True
    if mode == "cached-remote":
        details["executionInfo"] = {"cachedRemotely":True}
    if mode != "missing-attempt":
        event("testResult",dict(target,run=1,shard=1,attempt=1),"testResult",details)
    event("testSummary", target, "testSummary", {"overallStatus":"FAILED","totalRunCount":1})
elif label in ("//invalid:invalid", "//proof:claim"):
    status = 1
    if label=="//invalid:invalid":
        syntax(source)
    else:
        assert "prove! { ⊥ }" in Path("proof/src/main.rt").read_text()
        if mode!="unrelated-proof":
            path = "other" if mode=="wrong-source" else "proof"
            print("error: `main` has goals that proofs/ doesn't answer", file=sys.stderr)
            print(f" --> {path}/src/main.rt:1:4", file=sys.stderr)
            if mode == "trailing-text":
                print("INFO: previous goal prove, line 1 : false", file=sys.stderr)
            elif mode == "empty-goal":
                print("    goal prove, line 1 : ", file=sys.stderr)
            else:
                print("    goal prove, line 1 : false", file=sys.stderr)
    event("targetCompleted",target,"completed",{})
else:
    assert label in ("//:program","//skip:unchecked")
    package, name = label[2:].split(":")
    assert ("proved = False" in (Path(package)/"BUILD.bazel").read_text()) == bool(package)
    binary = (Path("bazel-out/k8/bin")/package/name).resolve()
    repeat = binary.exists()
    if not repeat or mode=="changed":
        binary.parent.mkdir(parents=True,exist_ok=True)
        binary.write_text("#!/bin/sh\nexit 1\n" if repeat else "#!/bin/sh\nexit 0\n")
        binary.chmod(0o700)
    group = {"name":"default","inlineFiles":[{"uri":binary.as_uri()}]}
    event("targetCompleted",target,"completed",{"success":True,"outputGroup":[group]})
    summary = {} if repeat and mode!="rebuilt" else {"actionsExecuted":"1"}
    event("buildMetrics",{}, "buildMetrics",{"actionSummary":summary})
code = {0:"SUCCESS",1:"BUILD_FAILURE",3:"TESTS_FAILED"}[status]
event("buildFinished",{}, "finished", {"exitCode":{"name":code,"code":status}})
events[0]["children"] = [e["id"] for e in events[1:]]
events[-1]["lastMessage"]=True
Path(option("--build_event_json_file")).write_text("".join(json.dumps(e)+"\n" for e in events))
sys.exit(status)
"""


@unittest.skipUnless(os.name == "posix", "uses executable fixture scripts")
class ProjectAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        tools = self.root / "build"
        tools.mkdir()
        for name in ("bazel", "rattle"):
            tool = tools / name
            tool.write_text(f"#!{sys.executable}\n" + TOOL, encoding="utf-8")
            tool.chmod(0o700)
        for name in ("core", "os", "access", "heap", "global", "alloc", "std"):
            folder = self.root / "library" / name
            folder.mkdir(parents=True)
            for suffix in (".rti", ".rtc", ".rts", ".rtg"):
                (folder / (name + suffix)).write_bytes(b"fixture")

    def invoke(
        self, mode: str, *, opt_in: bool = True
    ) -> subprocess.CompletedProcess[bytes]:
        (self.root / "build/mode").write_text(mode)
        args = [
            sys.executable,
            str(RUNNER),
            "--bazel",
            str(self.root / "build/bazel"),
            "--rattle-root",
            str(self.root),
            "--libraries",
            str(self.root / "library"),
            "--out",
            str(self.root / mode),
            "--timeout",
            "10",
        ]
        if opt_in:
            args.append("--allow-unproved")
        return subprocess.run(args, capture_output=True, timeout=30, check=False)

    def test_acceptance(self) -> None:
        result = self.invoke("ok")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"first indeterminate\nrepeat indeterminate", result.stdout)
        self.assertIn(b"skip skipped", result.stdout)
        self.assertIn(b"native failed", result.stdout)
        self.assertNotIn(b"verified", result.stdout)
        out = self.root / "ok"
        replay = json.loads((out / "repeat/replay.json").read_bytes())
        self.assertEqual(replay["verdict"], "indeterminate")
        self.assertIn("Unexpected Bazel invocation", " ".join(replay["diagnostics"]))
        for case, status in (
            ("first", 0),
            ("repeat", 0),
            ("proof", 1),
            ("native", 3),
            ("invalid", 1),
            ("standalone", 1),
            ("skip", 0),
        ):
            folder = out / case
            command = json.loads((folder / "command.json").read_bytes())
            self.assertEqual(command["returncode"], status)
            self.assertEqual(command["cwd"], str(out / "workspace"))
            self.assertEqual(
                (folder / "stdout").read_bytes().splitlines()[0], b"verified\xff"
            )
            self.assertTrue(
                (folder / "stderr").read_bytes().startswith(b"prefix\xfe\n")
            )
            if case != "standalone":
                self.assertIn(b"lastMessage", (folder / "events.jsonl").read_bytes())
            if case == "native":
                report = json.loads((folder / "report.json").read_bytes())
                self.assertEqual(report["configuration"], "k8")
                self.assertEqual(report["attempt_cache_hits"], 0)
                self.assertIn(
                    "--invocation_id=" + report["invocation"], command["argv"]
                )
            elif case != "standalone":
                report = json.loads((folder / "report.json").read_bytes())
                self.assertEqual(report["freshness"], "unbound")
                self.assertIsNone(report["actual_mode"])
                self.assertEqual(
                    report["requested_mode"], "unproved" if case == "skip" else "proved"
                )
            if case in ("invalid", "standalone"):
                self.assertTrue(
                    (folder / "stderr").read_bytes().endswith(b"tail\x80\n")
                )
                diagnostic = json.loads((folder / "diagnostics.json").read_bytes())[1]
                self.assertEqual(diagnostic["column"], 18)
                self.assertIsNone(diagnostic["code"])
        self.assertIn(
            "--unproved",
            json.loads((out / "standalone/command.json").read_bytes())["argv"],
        )

    def test_no_implicit_skip(self) -> None:
        result = self.invoke("denied", opt_in=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"--allow-unproved", result.stderr)
        self.assertFalse((self.root / "denied").exists())

    def test_rejects_wrong_evidence(self) -> None:
        for mode, message, case in (
            ("changed", b"Repeat build", "repeat"),
            ("rebuilt", b"Repeat build", "repeat"),
            ("stale", b"inconsistent failure events", "proof"),
            ("trailing-text", b"unanswered prove!", "proof"),
            ("empty-goal", b"unanswered prove!", "proof"),
            ("interrupted-compiler", b"Expected a compiler error", "standalone"),
            ("wrong-source", b"unanswered prove!", "proof"),
            ("unrelated-proof", b"unanswered prove!", "proof"),
            ("cached-local", b"deliberate native test failure", "native"),
            ("cached-remote", b"deliberate native test failure", "native"),
            ("missing-attempt", b"deliberate native test failure", "native"),
            ("skipped-test", b"deliberate native test failure", "native"),
            ("stale-test", b"deliberate native test failure", "native"),
            ("unrelated-test", b"deliberate native test failure", "native"),
            ("wrong-column", b"Unexpected syntax diagnostic", "standalone"),
        ):
            with self.subTest(mode=mode):
                result = self.invoke(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertTrue((self.root / mode / case / "stderr").is_file())

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def workflow_script(path: Path, step_name: str) -> str:
    lines = path.read_text().splitlines()
    start = lines.index(f"      - name: {step_name}")
    script = lines.index("          script: |", start) + 1
    body = []
    for line in lines[script:]:
        if line and not line.startswith("            "):
            break
        body.append(line[12:] if line else "")
    return "\n".join(body)


def run_sweep(script: str, state: dict) -> dict:
    wrapper = f"""
const state = JSON.parse(process.env.STATE)
const calls = []
const warnings = []
const github = {{rest: {{repos: {{}}, pulls: {{}}, git: {{}}}}}}
github.rest.repos.listBranches = Symbol('listBranches')
github.rest.pulls.list = Symbol('listPulls')
github.paginate = async (method, params) => {{
  if (method === github.rest.repos.listBranches) return state.branches
  return state.pulls[params.head] || []
}}
github.rest.git.getRef = async params => {{
  const ref = state.refs[params.ref]
  if (!ref) throw Object.assign(new Error('missing'), {{status: 404}})
  return {{data: {{object: {{sha: ref}}}}}}
}}
github.rest.git.deleteRef = async params => {{
  calls.push(params)
  if (state.deleteErrors.includes(params.ref)) throw Object.assign(new Error('delete failed'), {{status: 500}})
}}
const context = {{repo: {{owner: 'QuicqDev', repo: 'PyRattle'}}, eventName: 'schedule'}}
const core = {{warning: message => warnings.push(message)}}
const action = async () => {{
{script}
}}
;(async () => {{ await action(); process.stdout.write(JSON.stringify({{calls, warnings}})) }})().catch(error => {{ process.stderr.write(String(error)); process.exit(1) }})
"""
    result = subprocess.run(
        ["node", "-e", wrapper],
        check=False,
        env={
            **os.environ,
            "REPOSITORY": "QuicqDev/PyRattle",
            "STATE": json.dumps(state),
        },
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


@unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
class BranchCleanupWorkflowTests(unittest.TestCase):
    sha = "a" * 40
    branch = f"bot/{sha}"

    @classmethod
    def setUpClass(cls):
        cls.sweep = workflow_script(
            ROOT / ".github/workflows/bot-branch-cleanup.yml",
            "Reconcile bot branches without checking out code",
        )

    def state(self, *, pulls=None, current=None, branches=None, errors=None):
        return {
            "branches": branches
            or [{"name": self.branch, "commit": {"sha": self.sha}}],
            "pulls": {
                f"QuicqDev:{self.branch}": (
                    pulls
                    if pulls is not None
                    else [{"state": "closed", "head": {"sha": self.sha}}]
                )
            },
            "refs": {f"heads/{self.branch}": current or self.sha},
            "deleteErrors": errors or [],
        }

    def test_closed_unmerged_and_merged_leftovers_are_deleted(self):
        result = run_sweep(self.sweep, self.state())
        self.assertEqual(len(result["calls"]), 1)
        merged = run_sweep(
            self.sweep,
            self.state(pulls=[{"state": "closed", "head": {"sha": self.sha}}]),
        )
        self.assertEqual(len(merged["calls"]), 1)

    def test_open_open_plus_closed_no_pr_and_moved_are_kept(self):
        cases = (
            self.state(pulls=[{"state": "open", "head": {"sha": self.sha}}]),
            self.state(
                pulls=[
                    {"state": "open", "head": {"sha": self.sha}},
                    {"state": "closed", "head": {"sha": self.sha}},
                ]
            ),
            self.state(pulls=[]),
            self.state(current="b" * 40),
        )
        for state in cases:
            with self.subTest(state=state):
                self.assertEqual(run_sweep(self.sweep, state)["calls"], [])

    def test_wrong_name_is_kept(self):
        state = self.state(branches=[{"name": "bot/main", "commit": {"sha": self.sha}}])
        self.assertEqual(run_sweep(self.sweep, state)["calls"], [])

    def test_delete_failure_does_not_stop_next_branch(self):
        second = "b" * 40
        state = self.state(
            branches=[
                {"name": self.branch, "commit": {"sha": self.sha}},
                {"name": f"bot/{second}", "commit": {"sha": second}},
            ]
        )
        state["pulls"][f"QuicqDev:bot/{second}"] = [
            {"state": "closed", "head": {"sha": second}}
        ]
        state["refs"][f"heads/bot/{second}"] = second
        state["deleteErrors"] = [f"heads/{self.branch}"]
        result = run_sweep(self.sweep, state)
        self.assertEqual(len(result["calls"]), 2)
        self.assertEqual(len(result["warnings"]), 1)

    def test_no_workflow_uses_pull_request_target(self):
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            self.assertNotIn("pull_request_target", path.read_text(), path)

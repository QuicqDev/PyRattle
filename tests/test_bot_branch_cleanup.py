import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def workflow_script(path: Path, step_name: str) -> str:
    lines = path.read_text().splitlines()
    marker = f"      - name: {step_name}"
    start = lines.index(marker)
    script = lines.index("          script: |", start) + 1
    body = []
    for line in lines[script:]:
        if line and not line.startswith("            "):
            break
        body.append(line[12:] if line else "")
    return "\n".join(body)


def run_proposal(
    script: str, *, current_sha: str, missing=False, delete_error=None
) -> dict:
    wrapper = f"""
const calls = [], warnings = []
const github = {{rest: {{git: {{
  getRef: async () => {{ {"throw Object.assign(new Error('missing'), {status:404})" if missing else "return {data:{object:{sha:process.env.CURRENT_SHA}}}"} }},
  deleteRef: async args => {{ calls.push(args); {f"throw Object.assign(new Error('failed'), {{status:{delete_error}}})" if delete_error else "return {}"} }}
}}}}}}
const context = {{repo: {{owner:'QuicqDev',repo:'PyRattle'}}}}, core = {{warning: message => warnings.push(message)}}
const action = async () => {{
{script}
}}
;(async () => {{ await action(); process.stdout.write(JSON.stringify({{calls,warnings}})) }})().catch(error => {{ process.stderr.write(String(error)); process.exit(1) }})
"""
    result = subprocess.run(
        ["node", "-e", wrapper],
        check=False,
        env={**os.environ, "CURRENT_SHA": current_sha, "PROPOSAL_SHA": "a" * 40},
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def run_create(
    script: str,
    *,
    proposal_sha: str,
    proposal_ref_sha=None,
    parent_sha=None,
    missing=False,
):
    base_sha = "b" * 40
    proposal_ref_sha = proposal_sha if proposal_ref_sha is None else proposal_ref_sha
    parent_sha = base_sha if parent_sha is None else parent_sha
    wrapper = f"""
const calls = [], refs = [], commits = [], prs = []
const context = {{repo: {{owner:'QuicqDev',repo:'PyRattle'}}, payload: {{inputs: {{sha: process.env.PROPOSAL_SHA, title: 'Test title', body: 'Test body'}}}}}}
const github = {{rest: {{git: {{}}, pulls: {{}}, users: {{}}}}}}
github.rest.git.getRef = async args => {{
  calls.push(['getRef', args])
  if (args.ref === 'proposals/' + process.env.PROPOSAL_SHA) {{
    if (process.env.MISSING === '1') throw Object.assign(new Error('missing'), {{status: 404}})
    return {{data: {{object: {{sha: process.env.PROPOSAL_REF_SHA}}}}}}
  }}
  if (args.ref === 'heads/main') return {{data: {{object: {{sha: process.env.BASE_SHA}}}}}}
  throw Object.assign(new Error('missing'), {{status: 404}})
}}
github.rest.git.getCommit = async args => {{ calls.push(['getCommit', args]); return {{data: {{tree: {{sha: 'tree'}}, parents: [{{sha: process.env.PARENT_SHA}}]}}}} }}
github.rest.git.createCommit = async args => {{ commits.push(args); return {{data: {{sha: 'c'.repeat(40)}}}} }}
github.rest.git.createRef = async args => {{ refs.push(args); return {{}} }}
github.rest.pulls.create = async args => {{ prs.push(args); return {{data: {{user: {{id: 7}}, head: {{sha: 'c'.repeat(40)}}, html_url: 'https://example.test/pr'}}}} }}
github.rest.users.getByUsername = async () => {{ calls.push(['user']); return {{data: {{type: 'Bot', login: process.env.BOT_SLUG + '[bot]', id: 7}}}} }}
const core = {{notice: message => calls.push(['notice', message])}}
const action = async () => {{
{script}
}}
;(async () => {{ await action(); process.stdout.write(JSON.stringify({{calls, refs, commits, prs, error: ''}})) }})().catch(error => {{ process.stdout.write(JSON.stringify({{calls, refs, commits, prs, error: `Error: ${{error.message || error}} (status ${{error.status || ''}})`}})) }})
"""
    result = subprocess.run(
        ["node", "-e", wrapper],
        check=False,
        env={
            **os.environ,
            "PROPOSAL_SHA": proposal_sha,
            "PROPOSAL_REF_SHA": proposal_ref_sha,
            "BASE_SHA": base_sha,
            "PARENT_SHA": parent_sha,
            "BOT_SLUG": "pyrattle-bot",
            "MISSING": "1" if missing else "0",
        },
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def run_sweep(script: str, state: dict) -> dict:
    wrapper = f"""
const state = JSON.parse(process.env.STATE)
const calls = []
const getRefs = []
const warnings = []
const github = {{rest: {{repos: {{}}, pulls: {{}}, git: {{}}}}}}
github.rest.repos.listBranches = Symbol('listBranches')
github.rest.pulls.list = Symbol('listPulls')
github.paginate = async (method, params) => method === github.rest.repos.listBranches ? state.branches : (state.pulls[params.head] || [])
github.rest.git.getRef = async params => {{ getRefs.push(params); const sha = state.refs[params.ref]; if (!sha) throw Object.assign(new Error('missing'), {{status:404}}); return {{data: {{object: {{sha}}}}}} }}
github.rest.git.deleteRef = async params => {{ calls.push(params); if (state.deleteErrors.includes(params.ref)) throw Object.assign(new Error('failed'), {{status:500}}) }}
const context = {{repo: {{owner: 'QuicqDev', repo: 'PyRattle'}}, eventName: 'schedule'}}
const core = {{warning: message => warnings.push(message)}}
const action = async () => {{
{script}
}}
;(async () => {{ await action(); process.stdout.write(JSON.stringify({{calls, getRefs, warnings}})) }})().catch(error => {{ process.stderr.write(String(error)); process.exit(1) }})
"""
    result = subprocess.run(
        ["node", "-e", wrapper],
        check=False,
        env={
            **os.environ,
            "STATE": json.dumps(state),
            "REPOSITORY": "QuicqDev/PyRattle",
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

    @classmethod
    def setUpClass(cls):
        cls.proposal = workflow_script(
            ROOT / ".github/workflows/bot-pr.yml",
            "Remove proposal ref after verified PR creation",
        )
        cls.create = workflow_script(
            ROOT / ".github/workflows/bot-pr.yml",
            "Create a new bot commit and open the PR as the app",
        )
        cls.closed = workflow_script(
            ROOT / ".github/workflows/bot-branch-cleanup.yml",
            "Reconcile bot branches without checking out code",
        )

    def proposal_run(self, **kwargs):
        missing = kwargs.pop("missing", False)
        delete_error = kwargs.pop("delete_error", None)
        return run_proposal(
            self.proposal,
            current_sha=kwargs.pop("CURRENT_SHA", self.sha),
            missing=missing,
            delete_error=delete_error,
        )

    def test_proposal_exact_sha_is_deleted(self):
        result = self.proposal_run()
        self.assertEqual(
            result["calls"],
            [
                {
                    "owner": "QuicqDev",
                    "repo": "PyRattle",
                    "ref": f"proposals/{self.sha}",
                }
            ],
        )
        self.assertEqual(result["warnings"], [])

    def test_proposal_moved_missing_and_delete_error_are_safe(self):
        moved = self.proposal_run(CURRENT_SHA="b" * 40)
        self.assertEqual(moved["calls"], [])
        self.assertEqual(len(moved["warnings"]), 1)
        missing = run_proposal(self.proposal, current_sha=self.sha, missing=True)
        self.assertEqual(missing["calls"], [])
        self.assertEqual(len(missing["warnings"]), 1)
        failed = self.proposal_run(delete_error="500")
        self.assertEqual(len(failed["calls"]), 1)
        self.assertEqual(len(failed["warnings"]), 1)

    def test_create_reads_proposals_ref_and_rejects_invalid_inputs(self):
        good = run_create(self.create, proposal_sha=self.sha)
        self.assertEqual(
            good["calls"][0],
            [
                "getRef",
                {
                    "owner": "QuicqDev",
                    "repo": "PyRattle",
                    "ref": f"proposals/{self.sha}",
                },
            ],
        )
        self.assertEqual(
            [call[1]["ref"] for call in good["calls"] if call[0] == "getRef"],
            [f"proposals/{self.sha}", "heads/main"],
        )
        self.assertEqual(len(good["commits"]), 1)
        self.assertEqual(len(good["refs"]), 1)
        self.assertEqual(len(good["prs"]), 1)
        self.assertEqual(good["commits"][0]["parents"], ["b" * 40])
        self.assertEqual(good["commits"][0]["tree"], "tree")
        self.assertEqual(
            good["refs"][0],
            {
                "owner": "QuicqDev",
                "repo": "PyRattle",
                "ref": f"refs/heads/bot/{self.sha}",
                "sha": "c" * 40,
            },
        )
        self.assertEqual(good["prs"][0]["base"], "main")
        self.assertEqual(good["prs"][0]["head"], f"bot/{self.sha}")

        for kwargs, expected_error in (
            ({"proposal_ref_sha": "b" * 40}, "Error: Proposal SHA mismatch (status )"),
            ({"missing": True}, "Error: missing (status 404)"),
            (
                {"parent_sha": "c" * 40},
                "Error: Submit one commit directly on current main (status )",
            ),
        ):
            with self.subTest(kwargs=kwargs):
                rejected = run_create(self.create, proposal_sha=self.sha, **kwargs)
                self.assertEqual(rejected["error"], expected_error)
                self.assertEqual(rejected["commits"], [])
                self.assertEqual(rejected["refs"], [])
                self.assertEqual(rejected["prs"], [])

    def test_create_test_catches_missing_heads_prefix(self):
        mutated = self.create.replace("ref('heads/main')", "ref('main')")
        result = run_create(mutated, proposal_sha=self.sha)
        self.assertEqual(result["error"], "Error: missing (status 404)")
        self.assertEqual(result["commits"], [])

    def base_state(
        self, *, branch=None, pulls=None, current=None, branches=None, errors=None
    ):
        branch = branch or f"bot/{self.sha}"
        return {
            "branches": branches or [{"name": branch, "commit": {"sha": self.sha}}],
            "pulls": {
                f"QuicqDev:{branch}": pulls
                if pulls is not None
                else [{"state": "closed", "head": {"sha": self.sha}}]
            },
            "refs": {f"heads/{branch}": current or self.sha},
            "deleteErrors": errors or [],
        }

    def test_closed_and_merged_leftovers_are_deleted(self):
        self.assertEqual(len(run_sweep(self.closed, self.base_state())["calls"]), 1)
        merged = self.base_state(
            pulls=[
                {
                    "state": "closed",
                    "merged_at": "2026-01-01T00:00:00Z",
                    "head": {"sha": self.sha},
                }
            ]
        )
        self.assertEqual(len(run_sweep(self.closed, merged)["calls"]), 1)

    def test_open_no_pr_moved_and_wrong_name_are_kept(self):
        cases = [
            self.base_state(pulls=[{"state": "open", "head": {"sha": self.sha}}]),
            self.base_state(pulls=[]),
            self.base_state(current="b" * 40),
        ]
        for name in ("bot/main", "main", "t3/x"):
            cases.append(
                self.base_state(
                    branch=name,
                    pulls=[{"state": "closed", "head": {"sha": self.sha}}],
                    branches=[{"name": name, "commit": {"sha": self.sha}}],
                )
            )
        for state in cases:
            with self.subTest(state=state):
                self.assertEqual(run_sweep(self.closed, state)["calls"], [])

    def test_each_cleanup_guard_rejects_a_mutation(self):
        wrong = self.base_state(
            branch="bot/main",
            pulls=[{"state": "closed", "head": {"sha": self.sha}}],
            branches=[{"name": "bot/main", "commit": {"sha": self.sha}}],
        )
        open_pr = self.base_state(pulls=[{"state": "open", "head": {"sha": self.sha}}])
        no_pr = self.base_state(pulls=[])
        moved = self.base_state(current="b" * 40)
        mutations = (
            (
                "name",
                "if (!/^bot\\/[0-9a-f]{40}$/.test(branch.name)) continue",
                "if (false) continue",
                wrong,
            ),
            (
                "open",
                "if (!pulls.length || pulls.some(pull => pull.state === 'open')) continue",
                "if (!pulls.length) continue",
                open_pr,
            ),
            (
                "no-pr",
                "if (!pulls.length || pulls.some(pull => pull.state === 'open')) continue",
                "if (pulls.some(pull => pull.state === 'open')) continue",
                no_pr,
            ),
            (
                "sha",
                "if (!pulls.some(pull => pull.head.sha === current.data.object.sha)) continue",
                "if (false) continue",
                moved,
            ),
        )
        for label, original, replacement, state in mutations:
            with self.subTest(guard=label):
                self.assertEqual(run_sweep(self.closed, state)["calls"], [])
                mutated = run_sweep(self.closed.replace(original, replacement), state)
                if label == "no-pr":
                    self.assertEqual(mutated["calls"], [])
                    self.assertEqual(len(mutated["getRefs"]), 1)
                else:
                    self.assertNotEqual(mutated["calls"], [])

    def test_delete_failure_does_not_stop_next_branch(self):
        second = "b" * 40
        state = self.base_state(
            branches=[
                {"name": f"bot/{self.sha}", "commit": {"sha": self.sha}},
                {"name": f"bot/{second}", "commit": {"sha": second}},
            ]
        )
        state["pulls"][f"QuicqDev:bot/{second}"] = [
            {"state": "closed", "head": {"sha": second}}
        ]
        state["refs"][f"heads/bot/{second}"] = second
        state["deleteErrors"] = [f"heads/bot/{self.sha}"]
        result = run_sweep(self.closed, state)
        self.assertEqual(len(result["calls"]), 2)
        self.assertEqual(len(result["warnings"]), 1)

    def test_no_workflow_uses_pull_request_target(self):
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            self.assertNotIn("pull_request_target", path.read_text(), path)
        self.assertNotIn(
            "heads/proposal/", (ROOT / ".github/workflows/bot-pr.yml").read_text()
        )

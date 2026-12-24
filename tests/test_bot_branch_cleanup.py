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


def run_script(script: str, env: dict[str, str], *, missing=False, delete_error=None):
    wrapper = f"""
const calls = []
const warnings = []
const github = {{rest: {{git: {{
  getRef: async () => {{
    {"throw Object.assign(new Error('missing'), {status: 404})" if missing else "return {data: {object: {sha: process.env.CURRENT_SHA}}}"}
  }},
  deleteRef: async (_args) => {{
    calls.push(_args)
    {f"throw Object.assign(new Error('delete failed'), {{status: {delete_error}}})" if delete_error else ("throw Object.assign(new Error('missing'), {status: 404})" if missing else "return {}")}
  }},
}}}}}}
const context = {{repo: {{owner: 'QuicqDev', repo: 'PyRattle'}}}}
const core = {{warning: message => warnings.push(message)}}
const action = async () => {{
{script}
}}
;(async () => {{
  await action()
  process.stdout.write(JSON.stringify({{calls, warnings}}))
}})().catch(error => {{ process.stderr.write(String(error)); process.exit(1) }})
"""
    result = subprocess.run(
        ["node", "-e", wrapper],
        check=False,
        env={**os.environ, **env},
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
        cls.closed = workflow_script(
            ROOT / ".github/workflows/bot-branch-cleanup.yml",
            "Remove an unmerged same-repository bot branch",
        )

    def proposal_run(self, **kwargs):
        missing = kwargs.pop("missing", False)
        delete_error = kwargs.pop("delete_error", None)
        return run_script(
            self.proposal,
            {"PROPOSAL_SHA": self.sha, "CURRENT_SHA": self.sha, **kwargs},
            missing=missing,
            delete_error=delete_error,
        )

    def closed_run(self, **kwargs):
        missing = kwargs.pop("missing", False)
        delete_error = kwargs.pop("delete_error", None)
        return run_script(
            self.closed, kwargs, missing=missing, delete_error=delete_error
        )

    def test_proposal_exact_sha_is_deleted(self):
        result = self.proposal_run()
        self.assertEqual(
            result["calls"],
            [
                {
                    "owner": "QuicqDev",
                    "repo": "PyRattle",
                    "ref": f"heads/proposal/{self.sha}",
                }
            ],
        )
        self.assertEqual(result["warnings"], [])

    def test_proposal_moved_missing_and_delete_error_are_safe(self):
        moved = self.proposal_run(CURRENT_SHA="b" * 40)
        self.assertEqual(moved["calls"], [])
        self.assertEqual(len(moved["warnings"]), 1)
        missing = run_script(self.proposal, {"PROPOSAL_SHA": self.sha}, missing=True)
        self.assertEqual(missing["calls"], [])
        self.assertEqual(len(missing["warnings"]), 1)
        failed = self.proposal_run(delete_error="500")
        self.assertEqual(len(failed["calls"]), 1)
        self.assertEqual(len(failed["warnings"]), 1)

    def test_closed_bot_branch_is_deleted(self):
        result = self.closed_run(
            REPOSITORY="QuicqDev/PyRattle",
            HEAD_REPOSITORY="QuicqDev/PyRattle",
            HEAD_REF=f"bot/{self.sha}",
            MERGED="false",
        )
        self.assertEqual(
            result["calls"],
            [{"owner": "QuicqDev", "repo": "PyRattle", "ref": f"heads/bot/{self.sha}"}],
        )

    def test_closed_branch_rejects_merged_fork_wrong_and_missing(self):
        common = {
            "REPOSITORY": "QuicqDev/PyRattle",
            "HEAD_REPOSITORY": "QuicqDev/PyRattle",
            "MERGED": "false",
        }
        for ref, repository, merged in (
            ("bot/main", common["HEAD_REPOSITORY"], "false"),
            ("main", common["HEAD_REPOSITORY"], "false"),
            ("t3/x", common["HEAD_REPOSITORY"], "false"),
            (f"bot/{self.sha}", "fork/other", "false"),
            (f"bot/{self.sha}", common["HEAD_REPOSITORY"], "true"),
        ):
            with self.subTest(ref=ref, repository=repository, merged=merged):
                result = self.closed_run(
                    **{
                        **common,
                        "HEAD_REPOSITORY": repository,
                        "HEAD_REF": ref,
                        "MERGED": merged,
                    }
                )
                self.assertEqual(result["calls"], [])
        missing = self.closed_run(
            **{**common, "HEAD_REF": f"bot/{self.sha}"}, missing=True
        )
        self.assertEqual(
            missing["calls"],
            [{"owner": "QuicqDev", "repo": "PyRattle", "ref": f"heads/bot/{self.sha}"}],
        )
        self.assertEqual(len(missing["warnings"]), 1)

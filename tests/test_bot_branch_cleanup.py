import unittest

from scripts.bot_branch_cleanup import closed_bot_branch_is_safe, proposal_ref_is_safe


class BranchCleanupTests(unittest.TestCase):
    repository = "QuicqDev/PyRattle"
    sha = "a" * 40

    def test_proposal_ref_requires_exact_current_sha(self):
        self.assertTrue(
            proposal_ref_is_safe(
                self.repository, f"proposal/{self.sha}", self.sha, self.sha
            )
        )
        self.assertFalse(
            proposal_ref_is_safe(
                self.repository, f"proposal/{self.sha}", "b" * 40, self.sha
            )
        )
        self.assertFalse(
            proposal_ref_is_safe(
                self.repository, f"proposal/{self.sha}", self.sha, "b" * 40
            )
        )

    def test_proposal_missing_ref_is_safe_to_skip(self):
        self.assertFalse(
            proposal_ref_is_safe(self.repository, "proposal/" + self.sha, "", self.sha)
        )

    def test_closed_branch_rejects_forks_wrong_names_and_merges(self):
        branch = f"bot/{self.sha}"
        self.assertTrue(
            closed_bot_branch_is_safe(self.repository, self.repository, branch, False)
        )
        self.assertFalse(
            closed_bot_branch_is_safe(self.repository, "someone/other", branch, False)
        )
        self.assertFalse(
            closed_bot_branch_is_safe(
                self.repository, self.repository, "bot/main", False
            )
        )
        self.assertFalse(
            closed_bot_branch_is_safe(self.repository, self.repository, branch, True)
        )

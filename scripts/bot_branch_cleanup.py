"""Pure safety guards for automated PyRattle branch cleanup."""

import re

BOT_BRANCH = re.compile(r"^bot/[0-9a-f]{40}$")
PROPOSAL_BRANCH = re.compile(r"^proposal/[0-9a-f]{40}$")
SHA = re.compile(r"^[0-9a-f]{40}$")


def proposal_ref_is_safe(repository: str, ref_name: str, ref_sha: str, repository_sha: str) -> bool:
    """Return whether a proposal ref may be deleted."""
    return (
        repository == "QuicqDev/PyRattle"
        and bool(PROPOSAL_BRANCH.fullmatch(ref_name))
        and bool(SHA.fullmatch(ref_sha))
        and ref_sha == repository_sha
    )


def closed_bot_branch_is_safe(
    repository: str,
    head_repository: str,
    head_ref: str,
    merged: bool,
) -> bool:
    """Return whether a closed PR's head ref may be deleted."""
    return (
        repository == "QuicqDev/PyRattle"
        and head_repository == repository
        and not merged
        and bool(BOT_BRANCH.fullmatch(head_ref))
    )

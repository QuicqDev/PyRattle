# PyRattle bot pull requests

Use this opt-in path for new automated changes to QuicqDev/PyRattle.
GitHub records the app as the PR author, allowing an eligible human
maintainer to submit a formal review under their personal account.
Existing PRs retain their original authors. Repository review rules still apply.

## One-time owner setup

1. [Register a private GitHub App](https://github.com/organizations/QuicqDev/settings/apps/new)
   owned by QuicqDev, dedicated to PyRattle. Use the repository URL as the
   homepage. Disable webhooks. Grant repository **Contents** and **Pull requests**
   read and write, plus mandatory metadata read. Leave organization permissions
   empty. Do not grant workflow access or ruleset bypass.
2. Install the app using **Only select repositories** and select **PyRattle**
   alone. Never reuse this app for another installation.
3. After the workflow lands on main, create exactly one [workload federation policy](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/creating-a-workload-federation-policy-for-a-github-app)
   under the app's Credentials settings. Select GitHub Actions, repository
   QuicqDev/PyRattle, workflow file `.github/workflows/bot-pr.yml`, branch
   `main`, and only the `workflow_dispatch` event. Restrict the actor claim
   to the authorized dispatcher (for this setup, `ASH1998`).
4. Save the app's **Client ID** as the repository Actions variable
   [PYRATTLE_BOT_CLIENT_ID](https://github.com/QuicqDev/PyRattle/settings/variables/actions).
   No private key, server credential, global Git setting or default token
   permission change is needed. If federation is unavailable, leave the bot
   disabled.

## Submit a change

Start with a single reviewed commit directly on the latest main. Use the
PyRattle checkout with origin pointing to QuicqDev/PyRattle. Do not use this
path for workflow changes. Review all submitted content before pushing.
The proposal ref is public and retains the original commit attribution. It uses
the `refs/proposals/` namespace instead of a branch, so GitHub does not show
branch activity or a stale Compare & pull request banner for each proposal.

```sh
sha=$(git rev-parse HEAD)
git push origin "HEAD:refs/proposals/$sha"
gh workflow run bot-pr.yml --repo QuicqDev/PyRattle --ref main \
  -f sha="$sha" -f title="Describe the change" \
  -f body="Summarize the change, tests and issue references."
```

The workflow never checks out or executes the proposal. It copies the exact
tree into a new commit on a new `bot/<sha>` branch and opens the PR with
an installation token limited to PyRattle. It cannot update an existing
branch through this workflow. A duplicate branch stops the run. If PR
creation fails after branch creation, inspect that branch and the run log
before retrying with a fresh proposal. Do not force-push or reopen under a
personal account.

## Verify a submission

Open the [workflow run](https://github.com/QuicqDev/PyRattle/actions/workflows/bot-pr.yml)
and follow the PR link in its notices. Check these identities separately.

- The workflow actor is the human who dispatched the run.
- The PR author and the author and committer of the new commit should all
  be `quicqdev-pyrattle-bot[bot]`. The proposal commit keeps its original author.

Confirm that the PR targets `main` and contains only the intended changes.
An eligible maintainer can then open **Files changed** and select **Review
changes** from their personal account. Check the diff and required checks
before approving.

## Disable access

To disable access, remove the app's federation policy and uninstall the app.

## Branch cleanup

After the bot workflow verifies and opens a PR, it deletes `proposals/<sha>`
only when that ref still points to the exact submitted commit. A moved or
missing ref is left alone and produces a warning. The PR commit contains the
same tree, so deleting the proposal ref does not lose the proposed commit.

The bot branch reconciliation workflow runs on a closed pull request, daily at
04:17 UTC, and by manual `workflow_dispatch`. The pull-request trigger runs
only for a same-repository head. Scheduled and manual runs enumerate all
branches and paginate all pull requests, so a conflicted or otherwise missed
closed PR is handled by the next daily sweep. The job never checks out code or
executes PR content and has write access only to repository contents.

It considers only branch names matching `bot/` followed by 40 lowercase
hexadecimal characters. A branch is kept when it has no matching PR, any open
matching PR, or its current ref has moved since the closed PR head. Otherwise,
the workflow re-reads the ref immediately before deleting it and deletes only
when the current SHA exactly matches a closed PR head SHA. Missing refs and
delete failures produce warnings and do not stop processing other branches.

To recover a commit from a closed PR, open its **Commits** tab and copy the
commit SHA, or use the SHA shown in the PR timeline. The bot commit remains in
GitHub's commit database after its branch is deleted. If the commit is needed
locally, run `git fetch origin pull/<number>/head` and create a reviewed branch
from the fetched commit.

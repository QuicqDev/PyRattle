# Publish the documentation

The [project site](https://quicqdev.github.io/PyRattle/) uses GitHub Pages
with **GitHub Actions** as its source. Keep the case-sensitive `/PyRattle/`
prefix on links and assets.

## Review and release

First confirm the site, lockfile, guides, API generator and reviewed
`.github/workflows/pages.yml` are on `main`. Pushes never trigger
this workflow.
A maintainer must review the exact revision before dispatching a deployment. The SHA
checks establish revision identity but cannot establish independent review.

An authorized maintainer must submit the workflow through a regular pull
request with independent review. The [bot](../docs/bot-pr.md) cannot submit
workflow changes. Keep any bot proposal limited to non-workflow files.
Leave the app permissions, federation policy and branch rules intact.

Every pull request builds the site with read-only repository access. To
reproduce the build, start in the repository root with a clean Python 3.12
virtual environment and Node 22.

```sh
(cd website && npm ci --no-audit)
dist=$(mktemp -d)
python -m pip install --only-binary=:all: --require-hashes -r .github/build-requirements.txt
python -m build --wheel --no-isolation --outdir "$dist"
python -m pip install --no-index --no-deps "$dist/"*.whl
python website/scripts/build_api.py
(cd website && npm run build)
test -s "website/build/api/$(git rev-parse HEAD)/index.html"
```

The build downloads hash-checked public Python build tools and installs
PyRattle from the local wheel. It has no publishing credentials or OIDC
permission. Pull requests never upload a Pages artifact.

## Preserve published API links

On deployment day, save the trusted `github-pages` artifact from the successful
run with its run URL, full source SHA and SHA-256 digest. The default retention
period is one day. Verify the archive against the run's digest before extraction.
Before any later deployment, including rollback, follow the
[API retention guide](api-history/README.md). Pause deployment if the
trusted artifact is missing.

Copy only the last published artifact's `api/<sha>/index.html` to
`website/api-history/<sha>.html`. Verify its bytes and source label, review
the HTML and scripts, and merge the snapshot by PR before selecting the
next deployment SHA. Keep earlier snapshots. The generator restores only
committed snapshots from HEAD. Check the built API index for both revisions
and open the previous revision's `#pyrattl.Program.run_json` link.

## Deploy a reviewed revision

1. Review the changes since the last live revision, including workflow changes.
   Check the relevant PR approvals and successful builds. Copy the full
   lowercase 40-character SHA of the reviewed commit on `QuicqDev/PyRattle`
   from the `main` branch. A PR head SHA may differ from the merge SHA.
2. Open [Documentation](https://github.com/QuicqDev/PyRattle/actions/workflows/pages.yml),
   choose **Run workflow**, select **main**, paste that SHA into
   `reviewed_sha` and select **Run workflow** to publish.
3. Follow the run through the `github-pages` environment. Only a dispatch on
   the original repository's `main` can upload `website/build`. The input must
   match the run SHA. At the start of the deploy job, a point-in-time check
   compares remote `main` with that SHA. If they differ, review the new tip
   and dispatch again. After the check, `main` can advance while Pages
   publishes the reviewed artifact.

The separate deploy job uses the same run's artifact and only the Pages and
OIDC write permissions. It runs no checkout or package scripts. Keep PyPI
trusted publishing restricted to the release workflow.

## Verify a deployment

1. Open the [Documentation run](https://github.com/QuicqDev/PyRattle/actions/workflows/pages.yml)
   for the reviewed merge. Record its full commit SHA and deployment URL.
2. Open the [landing page](https://quicqdev.github.io/PyRattle/) with browser
   caching disabled. Follow Guides, First run and API, then return to the
   guide from the reference. Reload a deep link. Check the network panel for
   failed requests and confirm the logo, stylesheet and scripts load under
   `/PyRattle/`.
3. Compare [revision.txt](https://quicqdev.github.io/PyRattle/revision.txt)
   with the reviewed run SHA even if `main` has advanced.
   Follow the [API index](https://quicqdev.github.io/PyRattle/api/)
   to that same full SHA. Open a symbol link, reload its fragment and return
   to the index. Recheck the previous revision and anchor when present.
4. Search the reference for a visible symbol, then for a nonexistent name.
   Confirm the empty state and clear the query to restore all results. Record
   the run URL, SHA and results in the release notes or issue.

## First publication

On 2026-12-23, [run 51315873357](https://github.com/QuicqDev/PyRattle/actions/runs/51315873357)
published [revision `d0727374a7abce54cdc0cd405c46185d225df40a`](https://quicqdev.github.io/PyRattle/api/d0727374a7abce54cdc0cd405c46185d225df40a/).
The live revision and API page matched the artifact.

- Archive SHA-256 `9dfbf4271922f4223393360ca488270c0cb3e4e09aafcea8cffdf4617620f885`
- API page SHA-256 `bcea1aaf7703814ad778299558c223155e800ce2758c44d30668f329edc784b2`

## Failures and rollback

A failed build skips deployment and leaves the last successful site in place.
For a failed deployment, inspect the Pages logs and check the live SHA before
retrying. Allow for cache propagation. For a transient failure, dispatch
again only after confirming the reviewed SHA is still the tip of `main`.

If published content is broken, revert the offending change through a
reviewed pull request against `main`. Merge after validation, review the resulting
`main` commit and manually dispatch **Documentation** with its new full SHA.
Repeat the live checks against that SHA. Preserve branch history
and avoid redeploying an old run over newer changes.

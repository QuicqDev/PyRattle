# Retain published API links

Before the next deployment, preserve the API page from the last successful
publication. Use the trusted build artifact from that deployment and its
full source commit. Skip this step for the first publication. Keep all
previous snapshots so older bookmarks continue to work.

From the repository root, set `artifact` to the extracted site root and
`sha` to the published 40-character lowercase Git commit, then run

```sh
cp "$artifact/api/$sha/index.html" "website/api-history/$sha.html"
git add "website/api-history/$sha.html"
```

Submit the snapshot in a PR and merge it before building the next site.
Verify the page's source label and bytes against the published artifact.
Review the HTML and inline JavaScript as site code. Never copy the revision
listing or substitute a page built from a different checkout.

With the current checkout's wheel installed, run
`python website/scripts/build_api.py` and `npm --prefix website run build`.
The script replaces `website/static/api/`, restores snapshots from HEAD
(unstaged and staged edits are ignored), and generates the current page
and listing. No previous wheel, build cache or network fetch is needed.
Check both revisions in `website/build/api/index.html` and open the old
`api/<sha>/index.html#pyrattl.Program.run_json` link to verify the anchor.

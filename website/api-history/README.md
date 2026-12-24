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

## Retained deployment from 2026-12-23

- [Pages run 51323657056](https://github.com/QuicqDev/PyRattle/actions/runs/51323657056)
  built `eae9a327f6dae2833bf18b083e38a926b768224f`.
- The `github-pages` artifact (ID `17658327249`) had ZIP SHA-256
  `957601d925f3a535a2385f382d14fe031afbc8da0a4715b74593a4024c3e6c8d`.
  The retained HTML matched the deployed revision page byte for byte.

## Retained deployment from 2026-12-23 at 16:09 UTC

- [Pages run 51377715192](https://github.com/QuicqDev/PyRattle/actions/runs/51377715192)
  built `35ae066809cdb09e882465db9c3a6ae372f5f826`.
- The `github-pages` artifact (ID `17682370963`) had ZIP SHA-256
  `3682f401345122d6d3f7fd75a8bbcc95137b67a465749c55c2118448830b4d2c`.
  The retained HTML matched the deployed revision page byte for byte.

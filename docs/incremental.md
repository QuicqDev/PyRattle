# Incremental development trials

Use an explicit Bazel executable and a trusted workspace. Running a Bazel
target executes project code. Pass the base label, without the `.dev` suffix.

```python
from pyrattl.incremental import check_incremental
from pyrattl.project import Project

project = Project("/work/my-crate", bazel="/opt/bin/bazel", timeout=120.0)
trial = check_incremental(project, "//pkg:lib", prefix="io-read")
print(trial.target, trial.prefix, trial.command.returncode)
print(trial.command.stdout, trial.command.stderr)
```

This runs `bazel run //pkg:lib.dev -- --only io-read`. Omit `prefix` to run
`bazel run //pkg:lib.dev`. A prefix uses Rattle's AnTT spelling, with hyphens
between path components. The wrapper accepts ASCII letters, digits,
underscores and hyphens, with no leading hyphen. An empty prefix or invalid
target raises `ValueError` before launch.

A prefix can select several functions. Rattle may also check their callees.
For an inventory you already have, `trial.matching_candidates(["io-read",
"io-read_all", "io-write"])` returns `("io-read", "io-read_all")`. This
filters names only. It cannot establish which functions ran.

The [upstream trial](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/dev.bzl)
doesn't enumerate successful matches. `trial.matching_functions` is `None`
(unknown) unless a failed command reports the exact
[no-match diagnostic](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/rattle/src/sources.rt)
for this prefix on stderr, in which case it is `()`. Inspect the raw byte
streams for diagnostics even when Bazel exits successfully. Nonzero exits
also return a result. Launch errors and timeouts propagate.

Every call invokes Bazel. Rattle manages its own incremental cache. Python
neither reuses trial results nor validates cached evidence. **A trial gives
no proof verdict**, even for a selected function, a cache hit or a zero exit.
Use a normal verified build for verification.

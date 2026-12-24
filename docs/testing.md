# Run a declared Rattle test

Use a trusted Bazel executable and workspace. Pass the exact label of an
existing `rattle_test` declaration. At the [pinned revision](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl),
the macro wires the plain and I/O harnesses into this target. The caller
selects the rule. Python validates the label syntax without inspecting the
BUILD file or checking the rule kind.

```python
from pathlib import Path

from pyrattl.project import Project

project = Project(Path("/work/my-module"), bazel=Path("/opt/bin/bazel"))
result = project.test("//pkg:checks")
print(result.target, result.status, result.total_runs, result.cached_runs)
if result.status not in ("passed", "cached"):
    print(result.overall_status, result.command.returncode)
    print(result.command.stdout, result.command.stderr)
```

Each call runs `bazel test` with a fresh `--invocation_id` and a private JSON
Build Event Protocol (BEP) file. The equivalent function is
`pyrattl.testing.test(project, target)`. After cleanup, `result.events` retains
the original file bytes, including malformed data. It is empty if the file
was empty, missing or unreadable. `result.command` retains the arguments,
workspace, exit code, stdout and stderr. Configuration, launch and process
timeout exceptions propagate.

The parser checks the [Bazel 9.3.1 event schema][bep] for a matching
`test` start UUID (`result.invocation`), announced events, a finish matching
the process exit code and a final `lastMessage`. Build tool logs can follow
the finish. The requested label must have one non-aspect completion.
Summaries must match its configuration ID (`result.configuration`) and
agree on the outcome. A successful target or build with a `failureDetail`,
or a passing summary with failed logs, yields `indeterminate`. Each reported
attempt needs positive [run, shard and attempt numbers][ids].

When individual attempts are present, `result.attempt_cache_hits` counts
each attempt with `cachedLocally` or `executionInfo.cachedRemotely` once.
The count must agree with `totalNumCached`. Omitted protobuf flags default
to false and an omitted summary count defaults to zero. Missing attempts
leave the independent count unavailable (`None`).
A target summary alone can establish
`FAILED_TO_BUILD` when Bazel omits the test summary.

- `passed` requires `PASSED`, exit zero and at least one run.
  If individual test results appear, their count must match and every
  attempt must also be `PASSED`.
  `cached` means some or all of those runs came from cache. Counts describe
  Bazel attempts across shards and runs, not individual Rattle functions.
- `failed` and `timeout` require `FAILED` and `TIMEOUT` respectively with exit
  code 3. `flaky` requires `FLAKY` with exit zero. Each requires at least one run.
- `build_failed` requires explicit `FAILED_TO_BUILD` with exit code 1.
- `missing` means no report, an empty report or a complete stream without
  a matching summary. `indeterminate` covers unreadable reports, malformed,
  incomplete or conflicting evidence, and unsupported outcomes. Inspect the
  command diagnostics and raw events in either case.

No outcome establishes whether proofs ran or succeeded. This API has been
tested with simulated Bazel output. Live toolchain validation is pending.

[bep]: https://github.com/bazelbuild/bazel/blob/9.3.1/src/main/java/com/google/devtools/build/lib/buildeventstream/proto/build_event_stream.proto

[ids]: https://github.com/bazelbuild/bazel/blob/9.3.1/src/main/java/com/google/devtools/build/lib/buildeventstream/BuildEventIdUtil.java#L236-L252

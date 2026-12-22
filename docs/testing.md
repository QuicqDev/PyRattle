# Run a declared Rattle test

Use a trusted Bazel executable and workspace. Pass the exact label of an
existing `rattle_test` declaration. At the [pinned revision](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl),
the macro wires the plain and I/O harnesses into this target. The caller
selects the rule. Python validates the label syntax without inspecting the
BUILD file or checking the rule kind.

```python
from pathlib import Path

from pyrattl.project import Project
from pyrattl.testing import test

project = Project(Path("/work/my-module"), bazel=Path("/opt/bin/bazel"))
result = test(project, "//pkg:checks")
print(result.target, result.status, result.total_runs, result.cached_runs)
if result.status != "passed":
    print(result.overall_status, result.command.returncode)
    print(result.command.stdout, result.command.stderr)
```

Each call runs `bazel test` with a private, temporary JSON Build Event
Protocol file. The returned `TestResult` retains the command arguments,
working directory, exit code and both byte streams after the file is removed.
Configuration, launch and process timeout exceptions propagate.

- `passed` requires exit zero and a complete stream with one matching
  `PASSED` test summary reporting at least one run and zero cache hits.
  `cached` means some or all of those runs came from cache. Counts describe
  Bazel attempts across shards and runs, not individual Rattle functions.
- `failed`, `timeout` and `flaky` reflect the target's test summary.
  `build_failed` requires explicit `FAILED_TO_BUILD` evidence.
- `missing` means no report or no matching summary. `indeterminate` covers
  malformed or conflicting evidence, unsupported statuses, and a reported
  pass with a nonzero exit code. Inspect the command diagnostics in either case.

No outcome establishes whether proofs ran or succeeded. This API has been
tested with simulated Bazel output. Live toolchain validation is pending.

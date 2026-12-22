# Check project behavior offline

Run the regression suite from the repository root on POSIX with Python 3.10
or later. It needs a temporary directory where scripts can execute.

```sh
PYTHONPATH=src python -m unittest discover -s tests -p test_project_regression.py -v
```

Each test gives `Project` an explicit fake Bazel executable and a temporary
workspace. The child writes a small [Bazel Build Event Protocol][bep] JSON
stream to the requested path. The tests use default output groups, named
file sets, local file URIs and test summaries. The fake deliberately prints
`verified` even on failure.

- Check `build(project, target).program` before running anything. The suite
  runs the returned program and checks that leftover or ambiguous files
  cannot supply a replacement. Reusing unchanged files with old timestamps
  simulates a cache hit. Each invocation must identify its outputs again.
- Inspect the command exit status and raw streams for failures. A native test
  failure has its own test summary. Compiler diagnostics may contain invalid
  bytes or lack a source position.
- Check `verify(project, target).verdict` before relying on a result.
  Successful builds remain `indeterminate` without independent proof evidence.
  A failed command yields `failed`. Requesting an unproved report requires
  `allow_unproved=True` and leaves a visible `skipped` verdict.
- The [pinned binary rules][rules] can publish a sibling
  `program.verdict.axioms`. The suite supplies independent fixture digests
  to `proof_report` and checks that only matching [assumptions](assumptions.md)
  are exposed. Fresh conditional MIR assumptions leave native code and the
  linker trusted.

The fixture simulates the root label from the [external project](external-project.md).
Its native test target and failure diagnostics are synthetic. Live acceptance
still requires the pinned toolchain, including a repeat build, compiler and
proof failures, and a separate native test target.

[bep]: https://github.com/bazelbuild/bazel/blob/9.3.1/src/main/java/com/google/devtools/build/lib/buildeventstream/proto/build_event_stream.proto
[rules]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L235-L292

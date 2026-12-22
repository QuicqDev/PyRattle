# Running trusted tools in a workspace

Use an existing directory and explicitly select each executable. Construction
only checks the directory and timeout. It requires no Bazel files, searches
no PATH and runs no probes. Relative tool paths start at the workspace root.

```python
from pyrattl import Project
from pyrattl.project import validate_target

project = Project("/work/demo", bazel="tools/bazel", timeout=120)
target = validate_target("//examples/zlib:codec")
result = project.invoke("bazel", "build", target)
if result.returncode:
    print(result.stderr.decode("utf-8", errors="replace"))
result.check_returncode()
```

Use [`project.build(target)`](build.md), [`project.test(target)`](testing.md),
[`project.check(target)`](verify.md) or
[`project.check_incremental(target, prefix=None)`](incremental.md) for
single-target operations. Each validates its label before launching Bazel.
Both `pyrattl.Project` and `pyrattl.project.Project` expose the same class.

Use `rattle="/absolute/path/to/rattle"` and `invoke("rattle", ...)` for
direct compiler calls. Each invocation checks the selected executable and
starts a fresh process in the workspace. The parent directory stays unchanged.
The positive finite timeout defaults to 300 seconds. Launch errors and
`subprocess.TimeoutExpired` propagate.

The frozen result records `argv`, `cwd`, `returncode`, and byte streams
`stdout` and `stderr`. Calling `check_returncode()` raises
`subprocess.CalledProcessError` with both streams on nonzero exit.
A successful command alone does not establish proof status.

Use only trusted workspaces, tools and arguments. The low-level `invoke`
passes arguments directly and inherits the environment. It does no option
filtering or sandboxing. Capture is unbounded. For a target argument,
`validate_target` accepts a single explicit local label such as `//:app`
or `//pkg/sub:app`. Each component starts with an ASCII letter, digit or
underscore and may also contain dots, plus signs and hyphens after that.
Patterns, external repositories and slash-separated target names are excluded.

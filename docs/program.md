# Reusing a compiled program

Create a `Program` once to share an executable path, positional arguments,
a default timeout and output limits. Each call to `run`, `run_bytes` or
`run_json` starts a fresh process. Try these examples on Linux.

```python
from pyrattl import Program

echo = Program("/bin/cat", timeout=5)
assert echo.run(input="hello").stdout == "hello"
assert echo.run_json({"value": 42}, timeout=1) == {"value": 42}
```

`Program("./sort_numbers")` makes the executable path absolute against Python's
current working directory **at construction**. Changing directories later
leaves that path unchanged. Each child inherits the working directory at
call time. The executable is first opened when you run it. The standalone
`run` and `run_json` functions resolve relative paths on every call.

Arguments supplied at construction come first. For example,
`Program("./greet", "--formal").run("Alice")` passes `--formal` and `Alice`
as separate arguments without a shell.

`Program` validates the [timeout](execution.md) and [output limits](resources.md)
at construction. All three default to unlimited. For each of `timeout`, `stdout_limit` and `stderr_limit`,
omitting the keyword or passing `None` to a method inherits that default.
A number overrides it for one call. To run once without a configured limit,
use the standalone function with the same executable and arguments, or
create a second `Program` without that limit.

Pass `cwd` and `env` to individual methods. To reuse them, unpack a shared
mapping such as `options = {"cwd": "/tmp", "env": {"MODE": "test"}}` with
`echo.run(input="hello", **options)`. An explicit environment replaces
the inherited one.

`run` returns a `subprocess.CompletedProcess`. Pass `check=False` to inspect
a nonzero exit code. `run_json` sends one JSON line and returns the decoded
response. Both methods preserve the corresponding standalone function's
exceptions.

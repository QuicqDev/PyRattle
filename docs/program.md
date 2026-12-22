# Reusing a compiled program

Create a `Program` once to share an executable path, positional arguments and
a default timeout. Each call to `run` or `run_json` starts a fresh process.
For example, on Linux you can try both methods with an echo program.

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
as separate arguments without a shell. A numeric timeout in seconds overrides
the default for one call. Omitting it or passing `None` uses the configured
timeout, which defaults to no limit.

`run` returns a `subprocess.CompletedProcess`. Pass `check=False` to inspect
a nonzero exit code. `run_json` sends one JSON line and returns the decoded
response. Both methods preserve the corresponding standalone function's
exceptions.

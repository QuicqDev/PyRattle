# Running a process

Each call starts a fresh child process. Choose the function or matching
`Program` method based on the program's standard I/O protocol.

- `run(..., input=text)` uses UTF-8 and returns a `CompletedProcess[str]`.
  Both stdout and stderr convert CRLF and lone CR to LF. Use `run_bytes`
  for exact output.
- `run_bytes(..., input=data)` accepts bytes and returns a
  `CompletedProcess[bytes]`. Both stdout and stderr preserve arbitrary bytes,
  including NUL, invalid UTF-8 and CRLF sequences.
- `run_json(executable, payload, *args)` sends a UTF-8 JSON line and returns
  the decoded JSON response. Use `program.run_json(payload, *args)` on a
  configured program.

Pass a `str` to `run` and `bytes` to `run_bytes`. Mixing the two raises
`TypeError` before launch. Omitting input or passing `None` gives the child
immediate EOF.
Both functions raise `subprocess.CalledProcessError` on a nonzero exit by default.
Pass `check=False` to inspect the return code and captured streams yourself.
JSON calls always check the exit status.

Specify a finite timeout in seconds. Zero requests an immediate timeout.
Expiry raises `subprocess.TimeoutExpired`. Use `None` for no deadline on
standalone calls. On [Program](program.md) methods, `None` inherits the
configured timeout. Strings raise `TypeError` and nonfinite floats raise
`ValueError` before launch.

- Standalone synchronous `run` and `run_json` accept `int`, `float` and
  `fractions.Fraction`, with or without capture limits. A negative timeout
  means the deadline has passed. Booleans count as zero or one second.
- `run_bytes`, `Program` and [async](async.md) calls require a nonnegative
  `int` or `float`. Negative values raise `ValueError`. Booleans and
  fractions raise `TypeError`. These checks happen before launch.

For synchronous calls, even a finite timeout can exceed the operating
system's wait limits and raise `OverflowError`. Use a realistic deadline
or `None` for an unlimited wait on a standalone call.

## Child working directory and environment

All three functions and their corresponding methods accept `cwd` and `env`
as keyword-only options for a single call.

```python
import os
from pathlib import Path

from pyrattl import Program, run_bytes

work = Path("data")
data = b"\x00\xff\r\n"
result = run_bytes("./filter", input=data, cwd=work, env={"MODE": "raw"})

program = Program("./filter", "--quiet", timeout=5)
result = program.run_bytes(input=data, cwd=work, env={**os.environ, "MODE": "raw"})
```

The child inherits the caller's working directory unless you supply `cwd`.
The directory must exist. Relative executable paths resolve in the caller's
directory at call time, or at construction time for `Program`. In the example,
the child runs in `data` and the executable is still `./filter` in the caller's
directory.

Omitting `env` or passing `None` inherits the parent environment. As with
`subprocess.run`, a mapping replaces the child environment, even when empty.
The first call supplies only `MODE`. The second copies the parent environment
and overrides `MODE`, retaining variables such as `PATH`. Neither option
changes the parent process or subsequent calls.

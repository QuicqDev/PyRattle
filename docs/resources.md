# Resource use

Each call starts one direct child process. Use trusted programs whose
output size and lifetime you can control. Even a verified Rattle build
provides [no time or memory guarantee](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#what-a-verified-build-guarantees).

## Output memory

By default, `run`, `run_bytes` and `run_json` capture all of stdout and
stderr in memory, even on failure. A fast writer can exhaust memory before
a timeout expires. Set both `stdout_limit` and `stderr_limit` to bound
capture on both pipes. Each keyword accepts a nonnegative integer byte
count or `None` (unlimited). Zero allows only an empty stream. Negative
limits raise `ValueError` and other types, including booleans, raise
`TypeError` before launch.

```python
from pyrattl import OutputLimitExceeded, Program

program = Program("./rattle-cat", stdout_limit=65536, stderr_limit=4096, timeout=5)
try:
    reply = program.run_json({"message": "hello"}, stdout_limit=1024)
except OutputLimitExceeded as exc:
    print(f"{exc.stream} exceeded {exc.limit} bytes")
```

`Program` validates defaults at construction. On each method, an omitted
limit or `None` inherits that stream's default. An integer overrides it for
one call only.

The bridge counts bytes as it reads, before UTF-8 decoding and newline
conversion. Exactly the limit is allowed. On the first excess byte, the
bridge stops and reaps the direct child, closes its pipes and raises
`OutputLimitExceeded` (a `subprocess.SubprocessError`), even with
`check=False`. The error identifies the stream and limit without including
child output in the message. If both streams overflow, either may be
reported. No partial result is returned or parsed as JSON.

Budget separately for input, any unlimited stream, temporary buffers and
copies, UTF-8 decoding and JSON objects. Keeping results or exceptions can
keep captured data alive. For larger output, consider redirecting both
streams to files with appropriate storage limits using `subprocess`.

## Timeouts and descendants

The default `timeout=None` allows an indefinite wait. A numeric timeout is
in seconds and applies to communication with the child and waiting for it
to exit. On expiry, the bridge kills and waits for the direct child, then
raises `subprocess.TimeoutExpired`, even with `check=False`.

Allow extra time for process creation and cleanup. The timeout also excludes
JSON serialization and parsing. It is not a wall-clock deadline for the
whole call.

The bridge does not manage a process group or kill grandchildren. Descendants
can keep running after the direct child exits or is killed. Inherited pipes
can delay end-of-file and trigger a timeout. On Windows, inherited handles
can also delay cleanup after overflow or timeout while pipe workers finish.
If the entire process tree must stop together, use an external supervisor
that enforces that limit.

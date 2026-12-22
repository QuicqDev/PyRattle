# Resource use

Each `run` or `run_json` call starts one direct child process. Use trusted
programs whose output size and lifetime you can control.

## Output memory

Both calls capture all of stdout and stderr in the Python process, even with
`check=False` or when the program fails. There is no byte limit, truncation,
or streaming. A fast writer can exhaust memory before a timeout expires.
Budget for both streams, including diagnostics, and for temporary copies
during UTF-8 decoding. Keeping results or exceptions can keep output alive.

`run_json` also builds the complete request in memory. While parsing the
response, the captured text and the decoded Python objects can coexist.
For large or unpredictable output, limit what the program writes or use
`subprocess` directly to redirect both streams to files with appropriate
storage limits.

## Timeouts and descendants

The default `timeout=None` allows an indefinite wait. A numeric timeout is
in seconds and applies to communication with the child and waiting for it
to exit. On expiry, `subprocess.run` kills and waits for the direct child,
then raises `subprocess.TimeoutExpired`, even with `check=False`.

Allow extra time for process creation and cleanup. The timeout also excludes
JSON serialization and parsing. It is not a wall-clock deadline for the
whole call.

The bridge does not manage a process group or kill grandchildren. Descendants
can keep running after the direct child exits or is killed. If they inherit
stdout or stderr, they can keep a pipe open and delay end-of-file even after
the direct child exits. This can trigger a timeout or delay cleanup on
platforms that drain the pipes after killing the child. If the entire process
tree must stop together, use an external supervisor that enforces that limit.

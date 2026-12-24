# Handling errors in Python

These examples use the installed PyRattle package and Python itself as
the child process. Run the blocks in order. Each call deliberately fails.

## Missing executable or failed process

`run` takes a file path and does no `PATH` lookup. A missing file prevents
launch. A child that starts and exits with a nonzero status raises
`CalledProcessError` by default.

```python
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrattl import run

with TemporaryDirectory() as directory:
    try:
        run(Path(directory) / "missing")
    except FileNotFoundError:
        print("Check the executable path and working directory")

try:
    run(sys.executable, "-I", "-c", "raise SystemExit(2)")
except subprocess.CalledProcessError as exc:
    print("Exit status:", exc.returncode)
```

If a nonzero status is expected, pass `check=False` to [run](execution.md)
and inspect the result's `returncode`. Review captured stderr for clues
and redact sensitive data before logging it.

## Timeout, output overflow or invalid JSON

Set a timeout in seconds and a separate byte limit for each stream.
The timeout alone leaves capture unbounded.

```python
import json

from pyrattl import OutputLimitExceeded, run_json

def request(code, timeout=5):
    return run_json(
        sys.executable, {}, "-I", "-c", code,
        timeout=timeout, stdout_limit=16, stderr_limit=1024,
    )

try:
    request("import time; time.sleep(10)", timeout=0.1)
except subprocess.TimeoutExpired as exc:
    print("Timed out after", exc.timeout, "seconds")

try:
    request("print('1' * 17)")
except OutputLimitExceeded as exc:
    print(exc.stream, "exceeded", exc.limit, "bytes")

try:
    request("print('hello')")
except json.JSONDecodeError as exc:
    print("Invalid JSON at line", exc.lineno, "column", exc.colno)
```

On timeout or overflow, PyRattle stops the direct child. Descendants can
keep running. Check for side effects before retrying. Overflow returns no
partial result. See [resource limits](resources.md).

For UTF-8 output, [run_json](json.md) checks the exit status before parsing
stdout. If the child exits zero but parsing fails, make sure it writes
exactly one JSON document to stdout and sends logs to stderr.

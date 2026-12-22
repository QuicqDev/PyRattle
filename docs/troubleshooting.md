# Troubleshooting

Start with the [quickstart](../README.md#quickstart). If both round trips pass,
try the trusted binary directly from the same working directory with the same
arguments and input. Compare stdout, stderr and exit status separately.

## Installation and startup

- **No matching distribution or missing import** — Check `python --version`
  and `python -m pip show pyrattl` in the environment running your script.
  Use Python 3.10 or later. The installation and import name is `pyrattl`.
- **FileNotFoundError** — Check `Path.cwd()` and `Path(executable).resolve()`
  using `pathlib.Path`. Pass an absolute path if the working directory changes.
  If the file exists, check that its interpreter or dynamic loader is installed.
- **PermissionError or Exec format error** — Check execute permissions, mount
  options and the binary's target OS and architecture. On Linux, inspect the
  binary with `file ./hello_rattle`. Rebuild for the target if needed.

## Process failures

- **CalledProcessError** — Inspect the exception's `returncode`, `stdout` and
  `stderr` locally. For text calls, `run(..., check=False)` returns these fields
  even on a nonzero exit. A JSON call checks the exit status before parsing.
- **TimeoutExpired** — Check that the program reads a single request and exits.
  For line-based text input include a final `\n`. JSON calls add it automatically.
  Set `timeout` in seconds. The default has no time limit.
- **High memory use** — Both streams are buffered in memory. Bound the program's
  output or use a streaming interface such as `subprocess.Popen` for large data.

## Data errors

- **UnicodeDecodeError** — Ensure both stdout and stderr emit UTF-8, including
  diagnostics on failure.
- **TypeError or ValueError while encoding** — Use JSON-compatible values.
  Convert custom objects and replace non-finite numbers before calling `run_json`.
- **JSONDecodeError** — Inspect stdout for an empty response, progress logs or
  multiple documents. To inspect the raw response from a trusted echo program
  without parsing it, reproduce the request with `run`.

```python
import json
import sys
from pyrattl import run

line = json.dumps({"value": 42}, ensure_ascii=False, allow_nan=False) + "\n"
result = run(sys.executable, "-c", "print(input())", input=line,
             timeout=5, check=False)
print(result.returncode, repr(result.stdout), repr(result.stderr))
```

Substitute your program and its arguments for the interpreter and echo command.
Use synthetic data and redact output before sharing. Report suspected
vulnerabilities [privately](../SECURITY.md).

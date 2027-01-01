# Troubleshooting

Run the [first-run examples](first-run.md) in the same Python environment.
If those pass, check the trusted executable's absolute path, working directory
and individual arguments locally. Use synthetic input. The Python examples
check transport only and say nothing about native computation or proofs.

## Installation and startup

- **No matching distribution or missing import** — Check `python --version`
  and `python -m pip show pyrattl` in the environment running your script.
  Use Python 3.10 or later. The installation and import name is `pyrattl`.
- **FileNotFoundError** — Check `Path.cwd()` and `Path(executable).resolve()`
  using `pathlib.Path`. Pass an absolute path if the working directory changes.
  If the file exists, check that its interpreter or dynamic loader is installed.
- **Missing execute bit** — On Linux, `PermissionError` with `errno.EACCES`
  can also mean a parent directory blocks traversal or the mount is `noexec`.
  Inspect permissions with `ls -l ./hello_rattle`. Only if you own the file,
  trust its origin and intend to run it, restore owner execution with
  `chmod u+x ./hello_rattle`. Respect mount policy and avoid elevated privileges.
- **Wrong executable format** — For `OSError` with `errno.ENOEXEC` (Exec format
  error), inspect the trusted file with `file ./hello_rattle` and compare with
  `uname -m`. Rebuild for the host OS and CPU, or check a script's interpreter
  line. Do not pass an unknown file to a shell.

Both errors occur before a child can return a status or captured streams.
`check=False` cannot suppress them or a timeout.

## Process failures

- **subprocess.TimeoutExpired** — Check that the program reads one request
  and exits. For line-based text input include a final `\n`. JSON calls add it
  automatically. Set a finite `timeout` in seconds (unlimited by default).
  Check for blocked I/O before increasing it. The direct child is stopped,
  but [descendants may survive](resources.md#timeouts-and-descendants).
  Partial output can be sensitive. Check for side effects before retrying.
- **subprocess.CalledProcessError** — Inspect `returncode`, `stdout` and
  `stderr` locally. With `check=False`, `Program.run` and `Program.run_bytes`
  return these fields even on nonzero exit, as text and bytes respectively
  for the streams. `Program.run_json` checks status before parsing and returns
  only the decoded value on success.
- **High memory use** — Both streams are buffered in memory. Set
  [output limits](resources.md) or use a streaming interface for large data.

## Share a diagnosis safely

Keep paths, argv, input, captured streams and raw exceptions out of reports.
This example deliberately exits with status 7. It captures both streams locally
and prints only `Child exited with status 7.` Use the same handler around
any of the three [Program](program.md) methods.

```python
import errno
import subprocess
import sys
from pathlib import Path

from pyrattl import Program


def diagnosis(error):
    if isinstance(error, subprocess.TimeoutExpired):
        return "Timeout. Check input framing and blocked I/O before retrying."
    if isinstance(error, subprocess.CalledProcessError):
        return f"Child exited with status {error.returncode}."
    if error.errno == errno.EACCES:
        return "Permission denied. Check execute permissions and mount policy."
    if error.errno == errno.ENOEXEC:
        return "Wrong format. Check the target OS, CPU and script interpreter."
    return "Launch failed. Check the executable path and interpreter."


path = str(Path(sys.executable).absolute())
child = "import sys; print(input()); print(sys.argv[1], file=sys.stderr); sys.exit(7)"
argv = ("-I", "-c", child)
program = Program(path, *argv, timeout=5)
try:
    program.run("probe", input="sample\n")
except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
    print(diagnosis(error))
```

## Data errors

- **UnicodeDecodeError** — Ensure both stdout and stderr emit UTF-8, including
  diagnostics on failure.
- **TypeError or ValueError while encoding** — Use JSON-compatible values.
  Convert custom objects and replace non-finite numbers before calling `run_json`.
- **JSONDecodeError** — Inspect stdout for an empty response, progress logs or
  multiple documents. To inspect the raw response from a trusted echo program
  without parsing it, use `program.run(input=line, check=False)` with a
  synthetic JSON line and inspect the result locally.

Report suspected vulnerabilities [privately](../SECURITY.md).

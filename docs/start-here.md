# Start here with PyRattle

PyRattle is a small Python bridge for running a compiled [Rattle](https://github.com/anthropics/rattle)
program as a child process. It sends UTF-8 text, bytes or one JSON value over
standard input and returns the child’s output to Python. It does not include a
compiler or build a Rattle program for you.

This page is the shortest path from an empty Python environment to your first
call. Use a trusted executable, since the child runs with the same permissions
as your Python process.

## 1. Install the bridge

PyRattle supports CPython 3.10 through 3.15. Create a virtual environment and
install the package from PyPI with the interpreter that will run your code.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyrattl
```

The distribution and import names are both `pyrattl`. Check the installation
before continuing if pip reported an error.

## 2. Call a compiled program

Put the absolute path to your compiled Rattle executable in `binary`. The
example assumes that the program copies standard input to standard output.
Arguments are passed as separate Python values, without shell expansion or
`PATH` lookup.

```python
from pyrattl import run, run_json

binary = "/absolute/path/to/your/rattle-program"

text_result = run(binary, input="Hello, Rattle!\n", timeout=5)
print(text_result.stdout, end="")

json_result = run_json(binary, {"items": [3, 1, 2]}, timeout=5)
print(json_result)
```

`run` returns a `CompletedProcess` with `stdout`, `stderr` and `returncode`.
`run_json` sends one UTF-8 JSON line and decodes the one JSON value written to
standard output. A nonzero exit raises `subprocess.CalledProcessError` by
default. Keep diagnostics on stderr so stdout remains valid JSON.

If you do not have a Rattle executable yet, you can verify the Python bridge
with the interpreter itself as a stand-in. This is a text round trip only and
does not test Rattle compilation.

```sh
.venv/bin/python -I - <<'PY'
import subprocess
subprocess.run([".venv/bin/python", "-I", "-X", "utf8", "-c", """
from pyrattl import run
message = "Hello, Rattle!\n"
reply = run("/bin/cat", input=message, timeout=5)
if reply.stdout != message:
    raise RuntimeError("the child changed the reply")
print("Text round trip passed")
"""], check=True)
PY
```

Expected output

```text

Text round trip passed
```

## 3. Continue with the hosted guides

The [PyRattle documentation site](https://quicqdev.github.io/PyRattle/) has
the full guides and searchable API reference.

- [Installation and executable discovery](installation.md) covers wheel
  checks, existing binaries and optional compiler setup.
- [Text, bytes and JSON execution](execution.md) documents inputs, outputs,
  timeouts and errors.
- [Build a Rattle program](build.md) explains the trusted Bazel workflow.
- [The developer guide](developers.md) works through a protocol and typed
  adapter.
- [Troubleshooting](troubleshooting.md) lists common launch and decoding
  failures.

For a runnable Python-only text and JSON example, see [First run](first-run.md).

# Send Unicode text and JSON with PyRattle

Use Python 3.10 or newer to send a message to a child process and read its
reply. A second copy of Python will stand in for a compiled Rattle program.
You can try both calls without a repository checkout, Rattle, or Bazel.

## Install the PyPI release

In an empty directory, run these commands in a POSIX shell. Use
`pyrattl` (without a final `e`) for both installation and imports.

```sh
python -m venv .venv
.venv/bin/python -m pip install pyrattl==0.0.1
```

## Run the example

Save this as `first_run.py` in the same directory using UTF-8.

```python
import sys

from pyrattl import run, run_json

echo = ("-X", "utf8", "-c", "import sys; sys.stdout.write(sys.stdin.read())")

message = "Hello, 雪!\n"
result = run(sys.executable, *echo, input=message, timeout=5)
assert result.stdout == message
print(result.stdout, end="")

request = {"city": "Montréal", "temperatures": [-3, 0, None]}
reply = run_json(sys.executable, request, *echo, timeout=5)
assert reply == request
print(reply["city"], reply["temperatures"])
```

Run the file with the interpreter that installed PyRattle.

```sh
.venv/bin/python -X utf8 first_run.py
```

Expected output

```text
Hello, 雪!
Montréal [-3, 0, None]
```

Each call starts a fresh process. `sys.executable` points to your Python
interpreter, and `*echo` tells it to copy standard input to standard output
in UTF-8. The first assertion checks the entire text, including the newline.

`run_json` sends one [JSON line](json.md) and decodes the reply for you.
The second assertion checks the whole dictionary, including the value that
travels as JSON `null` and comes back as Python `None`.

## Troubleshooting

- **No module named pyrattl** — Repeat the install command in the directory
  containing `.venv` and use `.venv/bin/python` for both commands.
- **Garbled characters or a Unicode error** — Save the file as UTF-8,
  use a UTF-8 terminal and keep `-X utf8` on both Python processes.
- **JSONDecodeError** — Check that the child writes exactly one JSON value
  to stdout. Send logs to stderr. See [troubleshooting](troubleshooting.md)
  for other process errors.

## Move to a Rattle program

The **PyPI 0.0.1** release provides `run` and `run_json`. If you have a
trusted compiled program that echoes input, replace `sys.executable` in
both calls with its absolute path and remove `*echo`. The program runs
with your permissions.

The guides below use **checkout-only features** such as `Program`,
`Project` and the CLI. Follow the [source installation steps](installation.md)
in a fresh virtual environment to keep the source installation
separate from the PyPI release.

- [Build a native executable](build.md) from a trusted Bazel target.
- [Understand proof limitations](proof.md). A successful build alone
  leaves the proof verdict indeterminate.
- [Wrap a JSON program in a typed adapter](adapter.md) using a Python reference program.
- [Run project workflows](project.md) to build, test and check targets in a workspace.

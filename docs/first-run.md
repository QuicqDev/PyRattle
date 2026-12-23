# Send Unicode text and JSON with PyRattle

Use Python 3.10 or newer to send a message to a child process and read its
reply. A second copy of Python will stand in for a compiled Rattle program.
You can try both calls without a repository checkout, Rattle, or Bazel.

## Install the PyPI release

On Ubuntu, open Files and go to your Home folder. Press **Ctrl+Shift+N**
to make a new folder called `pyrattle-first-run`. If the name is taken,
choose a fresh name. Open the empty folder, right-click the blank space
and choose **Open in Terminal**. Keep this window open for the exercise.

Run these commands one at a time. The first creates a private Python
environment in the folder. The second downloads and installs the package
from PyPI. Use `pyrattl` (without a final `e`) for both installation and
imports. Stop if either command fails.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyrattl==0.0.1
```

## Run the example

Open Ubuntu’s Text Editor and paste the following code into a new document.
Press **Ctrl+Shift+S** to save it in the folder you just created. Use the
name `first_run.py` with no extra `.txt` extension and keep the default
UTF-8 encoding. Return to the same Terminal window after saving.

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

## Clean up

Close the editor and Terminal when you finish. To remove the exercise,
open its folder in Files and press **Ctrl+H** to show hidden files.
Check that it contains only `first_run.py` and the `.venv` folder you
created. If so, return to Home and move the exercise folder to Trash.
If you see anything unfamiliar, leave the folder in place.

## Troubleshooting

- **Missing python3, venv or ensurepip** — Ask for help installing Python 3
  and the matching `python3-venv` package on Ubuntu.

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

For `Program`, `Project` and the CLI, install the
[unpublished 0.1.0 build](installation.md) in a separate virtual environment.
Run `pyrattl --version` there to confirm the version.

- [Build a native executable](build.md) from a trusted Bazel target.
- [Understand proof limitations](proof.md). A successful build alone
  leaves the proof verdict indeterminate.
- [Wrap a JSON program in a typed adapter](adapter.md) using a Python reference program.
- [Run project workflows](project.md) to build, test and check targets in a workspace.

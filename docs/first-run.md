# Exercise the text, bytes and JSON transports

Use Python 3.10 or newer to send a message to a child process and read its
reply. A second copy of Python will stand in for a compiled Rattle program.
You can try all three transport calls without a repository checkout, Rattle,
or Bazel.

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
.venv/bin/python -m pip install pyrattl==0.1.3
```

## Run the example

Open Ubuntu’s Text Editor and paste the following code into a new document.
Press **Ctrl+Shift+S** to save it in the folder you just created. Use the
name `first_run.py` with no extra `.txt` extension and keep the default
UTF-8 encoding. Return to the same Terminal window after saving.

```python
from pathlib import Path
import sys

from pyrattl import Program

python = str(Path(sys.executable).resolve())
echo_text = (
    "-I", "-X", "utf8", "-c",
    "import sys; print(sys.argv[1], file=sys.stderr); "
    "sys.stdout.write(sys.stdin.read())",
    "text-argv",
)

message = "Hello, 雪!\n"
text = Program(python, *echo_text, timeout=5)
result = text.run(input=message, check=False)
assert result.args == [python, *echo_text]
assert result.returncode == 0
assert result.stdout == message
assert result.stderr == "text-argv\n"
assert text.run(input="").stdout == ""
print(result.stdout, end="")

raw = b"zero\x00invalid-utf8-\xff\r\n"
echo_bytes = (
    "-I", "-c",
    "import sys; sys.stderr.buffer.write(b'bytes-stderr'); "
    "sys.stdout.buffer.write(sys.stdin.buffer.read())",
    "bytes-argv",
)
binary = Program(python, *echo_bytes, timeout=5)
result = binary.run_bytes(input=raw, check=False)
assert result.args == [python, *echo_bytes]
assert result.returncode == 0
assert result.stdout == raw
assert result.stderr == b"bytes-stderr"

assert binary.run_bytes(input=b"").stdout == b""

request = {"city": "Montréal", "values": [-3, 0, False, None]}
json_argv = ("-I", "-X", "utf8", "-c", (
    "import json, sys; request = json.load(sys.stdin); "
    "print(json.dumps({'request': request, 'argv': sys.argv[1:]}))"
), "json-argv")
reply = Program(python, *json_argv, timeout=5).run_json(request)
assert isinstance(reply, dict)
assert isinstance(reply["request"], dict)
assert isinstance(reply["request"]["city"], str)
values = reply["request"]["values"]
assert isinstance(values, list)
assert [type(value) for value in values] == [int, int, bool, type(None)]
assert isinstance(reply["argv"], list)
assert reply == {"request": request, "argv": ["json-argv"]}
print(reply["request"]["city"], reply["argv"])
```

Run the file with the interpreter that installed PyRattle.

```sh
.venv/bin/python -X utf8 first_run.py
```

Expected output

```text
Hello, 雪!
Montréal ['json-argv']
```

Each call starts a fresh process. `Path(sys.executable).resolve()` gives an
explicit executable path, and each argument is a separate argv item. The
`run` and `run_bytes` calls use `check=False` so their `returncode`, `stdout`
and `stderr` can be inspected directly. Text output is decoded as UTF-8 and
normalizes line endings. Bytes output preserves NUL, invalid UTF-8 and CRLF.

`run_json` sends one [JSON line](json.md) and decodes the reply for you.
Python considers zero equal to false, so the example checks the exact types
before comparing values. The final assertion checks both the JSON value and the explicit child argv.
JSON calls always check the child status and return the decoded value rather
than a `CompletedProcess`.

This exercise is a **transport reference check**. It shows that the installed
PyRattle wheel can launch a trusted child and carry text, bytes and JSON over
standard streams. The Python child only echoes text and bytes and wraps the
JSON request. It performs no Rattle computation. A passing transport check
does not compile a Rattle program, run Rattle tests, or establish a proof
verdict for an executable.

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

Try this separate example before cleanup. Replace the contents of
`first_run.py` and run it again with `.venv/bin/python -X utf8 first_run.py`.
Ubuntu’s `/bin/cat` echoes input unchanged. Expect empty stderr and the
original JSON object without the Python child’s `request` and `argv` wrapper.

```python
from pyrattl import Program

echo = Program("/bin/cat", timeout=5)
text = echo.run(input="雪\n")
assert (text.returncode, text.stdout, text.stderr) == (0, "雪\n", "")
raw = b"\x00\xff\r\n"
binary = echo.run_bytes(input=raw)
assert (binary.returncode, binary.stdout, binary.stderr) == (0, raw, b"")
message = {"city": "Montréal"}
assert echo.run_json(message) == message
print("Echo passed")
```

Expect `Echo passed`. For a trusted compiled echo program, replace
`/bin/cat` with its absolute path and pass any required arguments after
the path in `Program`. It runs with your permissions. For a program that
computes a result, change the expected output and stderr to match its
contract. Use `run_json` only for a one-line JSON protocol.

- [Build a native executable](build.md) from a trusted Bazel target.
- [Understand proof limitations](proof.md). A successful build alone
  leaves the proof verdict indeterminate.
- [Wrap a JSON program in a typed adapter](adapter.md) using a Python reference program.
- [Run project workflows](project.md) to build, test and check targets in a workspace.

## Clean up

Close the editor and Terminal when you finish. To remove the exercise,
open its folder in Files and press **Ctrl+H** to show hidden files.
Check that it contains only `first_run.py` and the `.venv` folder you
created. If so, return to Home and move the exercise folder to Trash.
If you see anything unfamiliar, leave the folder in place.

# Start here with PyRattle

PyRattle lets a Python program send information to another program and
read the answer. For example, a team might have a tool written in Rattle
that counts words. A Python report could send it a paragraph and put the
count into a table without anyone copying numbers between windows.

If you already have an app that does this for you, you can keep using it.
You only need this exercise if you want to see how the two programs talk
or check that the Python part works on your computer.

## What you need

- A computer running Ubuntu 24.04 on a 64-bit Intel or AMD processor
  (x86-64). You can check under **Settings → System → About**.
- Standard Python (CPython) 3.10 through 3.15 with the ability to create
  a temporary Python environment. The exercise checks this for you.
- Internet access and permission to download a Python package from PyPI,
  the public Python package directory.

This is the supported setup for the Python bridge. If you're unsure
about your computer or you're using a managed device, ask the person who
looks after it before installing anything. You won't need an administrator
password, a Rattle compiler or any of your own documents.

## Send a message and get it back

You'll send a greeting to `cat`, a program included with Ubuntu that
copies back what it receives. The character 雪 means snow. Seeing it
come back intact checks that the programs can exchange more than plain
English letters.

1. Press **Ctrl+Alt+T** to open Terminal. This window lets you type
   instructions. The line that ends in `$` is the prompt, where Ubuntu
   waits for your next instruction.
2. Copy the line below. Click inside Terminal, paste with **Ctrl+Shift+V**
   and press **Enter**.

```sh
python3 --version
```

Look for a version such as `Python 3.12.3`. If the first two numbers are
outside 3.10 through 3.15, or you see an error, stop and get help below.

The next block creates a temporary folder, downloads **pyrattl 0.0.1**
and checks the file against a fingerprint published by
[PyPI](https://pypi.org/project/pyrattl/0.0.1/#files). It installs the
package only in that folder. The greeting stays on your computer.

Copy the **whole block**, including the last line containing just `PY`.
Paste it into the same window and press **Enter**. If Terminal asks you
to confirm a multiline paste, check that it matches the block first.

```sh
python3 -I - <<'PY'
import subprocess
import tempfile
import venv
from pathlib import Path

with tempfile.TemporaryDirectory(prefix="pyrattle-lesson-") as folder:
    print("Preparing a temporary copy of Python...", flush=True)
    venv.create(folder, with_pip=True)
    python = Path(folder) / "bin" / "python"
    wheel = "c92b8cb7f7097c861a23ae0f19eb9ba5c9b2a39ae7a6b4cdfc8708111598b104"
    subprocess.run(
        [python, "-I", "-m", "pip", "install", "--quiet", "--no-cache-dir",
         "--disable-pip-version-check", "--only-binary=:all:", "--no-deps",
         "--require-hashes", "-r", "/dev/stdin"],
        input=f"pyrattl==0.0.1 --hash=sha256:{wheel}\n",
        text=True, check=True,
    )
    subprocess.run([python, "-I", "-X", "utf8", "-c", """
from pyrattl import run
message = "Hello, 雪!"
reply = run("/bin/cat", input=message, timeout=5)
if reply.stdout != message:
    raise RuntimeError("The reply changed.")
print("Received:", reply.stdout)
"""], check=True)
print("Temporary folder removed.")
PY
```

### What success looks like

```text
Preparing a temporary copy of Python...
Received: Hello, 雪!
Temporary folder removed.
```

The middle line appears only after Python checks the reply against the
original message. The last line confirms cleanup. You can close Terminal.
There is no package to uninstall. If you try again, the exercise downloads
a fresh copy.

## If you get stuck

- **You see `>` and nothing happens.** Terminal is waiting for the rest
  of the block. Press **Ctrl+C** to cancel, then copy through the final
  `PY` and try again.
- **You see `command not found`, `venv` or `ensurepip` in an error.**
  Ask for help setting up Python 3 and the matching `python3-venv`
  package on Ubuntu.
- **The download fails.** Check your connection. If you see a certificate
  error, a hash mismatch or a password request, stop. Keep the safety
  checks in place and contact your computer administrator.
- **The snow character looks like a box.** If the last line confirms
  cleanup, the message matched. Your terminal font may lack that character.

The exercise normally removes its folder even after an error. If you
closed the window mid-run or the error persists, ask your support team
for help. Share your Ubuntu and Python versions, the step you reached and
the first error line. Remove names, private paths and passwords before
sharing. Avoid deleting unfamiliar folders.

## What this tells you

This exercise uses the **published PyPI 0.0.1** package. It checks the
Python connection to a local program. **Native Rattle support is still
pending verification.** A successful greeting cannot confirm
whether a particular Rattle program builds or is safe to run. Only run
programs from people you trust because they can access your files.

For a second exercise with the published package, try
[exchanging text and structured data](first-run.md). The **unreleased
0.1.0** source checkout adds tools for working with projects. If you're
setting up a project, see the [developer guide](developers.md) or the
[guide for coding agents](agents.md).

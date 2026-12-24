# Beginner path

This is the shortest route to a working PyRattle example. It uses Python as
the child process, so it does not require a Rattle compiler or Bazel.

## 1. Install

Create a virtual environment with Python 3.10 through 3.15 and install the
published package.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyrattl
```

## 2. Try a text and JSON round trip

Run the [quickstart](../README.md#quickstart). It sends text and one JSON
document to a small Python echo process and prints the result.

For a guided terminal exercise, follow [Start here](start-here.md). For a
second example with Unicode text and structured data, see [First run](first-run.md).

## 3. Use a Rattle executable

Once the Python-only example works, read [the installation guide](installation.md)
and [call a program](execution.md). Build or obtain the executable separately
and pass its reviewed path to PyRattle. PyRattle does not search `PATH` or
provide a compiler.

## 4. Find help

Use [Troubleshooting](troubleshooting.md) for launch, timeout and output
errors. The [developer guide](developers.md) covers application integration.
Automated coding work belongs in the [agent guide](agents.md).

Release, proof, artifact and recovery procedures are collected under
[Maintainer documentation](maintainer.md).

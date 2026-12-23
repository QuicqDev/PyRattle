# Testing the Python bridge

From the repository root, install the package in a Python 3.10+ virtual
environment and run the fast suite. These tests need no Rattle installation.

```sh
python -m pip install .
python -I -m unittest discover -s tests -v
```

## Rattle integration

Supply a trusted, externally compiled Rattle `cat` executable for your platform.
It must copy stdin to stdout through EOF and exit successfully. The tests
check multiline UTF-8 text and decoded JSON values, including the distinction
between a boolean and a number. Both calls require exit zero and empty stderr.
Echoing JSON tests transport only. The runner executes the
file directly and cannot verify its provenance. It never builds or downloads it.

For an optional local run, use the absolute path to the executable.

```sh
python -I integration/run.py --cat /absolute/path/to/rattle-cat
```

Omitting `--cat` or supplying a missing or non-executable file produces a
visible unittest skip locally. Relative paths are always rejected.

For required verification, run the following with the real compiled fixture.

```sh
python -I integration/run.py --required --cat /absolute/path/to/rattle-cat
```

Required mode exits nonzero if the fixture is unavailable, any test skips,
no tests run, or a test fails or errors. A local run with `/bin/cat` only
checks the harness. Real Rattle verification remains blocked until the compiled
Rattle fixture is supplied.

# Echo one argument

Use Python 3.10+ with the wheel built from the same PyRattle checkout.
The starter uses `Program` and capture limits that may be absent from PyPI.
From the repository root in a fresh virtual environment, run these POSIX
commands to build a standalone Python application archive.

```sh
python -m pip install .
work=$(mktemp -d)
python -I -m pyrattl init "$work/demo"
cd "$work"
python -m zipapp demo -m main:main -o echo.pyz
python -I echo.pyz --message "Hello, 雪"
```

Expect one line, `Hello, 雪`. The archive needs the installed package at
runtime. From inside a copied or initialized project you can also run
`python -I main.py` directly. Both commands use a Python stand-in by
default. They start a child, check its exit status and compare stdout
exactly. Use a short, single-line message without secrets. Arguments can
be visible to other processes. Each output stream is limited to 4096 bytes.

## Try the Rattle source

The optional Bazel project follows the
[pinned external example](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/outside).
Use a trusted, complete upstream checkout at that revision with a compatible
compiler already at `rattle/build/rattle`. Edit `MODULE.bazel` to point
`../rattle` at the directory containing upstream's Rattle `MODULE.bazel`.
On an upstream-supported Linux host with Bazelisk as `bazel`, run inside
the copied project after reviewing all build inputs. Bazelisk may download
Bazel. For PyRattle's `--bazel` option, supply a separate trusted
[native Bazel 9.3.1](https://github.com/QuicqDev/PyRattle/blob/main/docs/cli.md#choose-bazel)
executable.

```sh
bazel build //:program &&
    bin_dir=$(bazel info bazel-bin) &&
    python -I main.py "$bin_dir/program" --message "Hello, 雪"
```

Only run trusted binaries. Both Bazel and the program execute with your
permissions. The Rust-dialect example expects one argument and prints it
with a newline. Its compilation and runtime behavior still need live
validation. The Python smoke test establishes no Rattle proof or build result.

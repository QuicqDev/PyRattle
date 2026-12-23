# Echo one argument

From this directory, use the Python 3.10+ environment that ran
`pyrattl init`. The starter needs `Program` and capture limits from the
the published `pyrattl>=0.1.0` wheel or a wheel built from the current checkout.

```sh
python -I main.py --message "Hello"
```

Expect one line, `Hello`. By default, a Python child echoes the message.
The starter checks its exit status and compares stdout exactly. Use a
short, single-line message without secrets. Arguments can be visible to
other processes. Each output stream is limited to 4096 bytes.

## Pass a trusted executable

On Linux, try a trusted `/bin/echo` or substitute the path to your own
program that prints its first argument followed by a newline.

```sh
python -I main.py /bin/echo --message "Hello"
```

## Package the Python starter

Choose an unused output path outside this directory. The archive still
needs PyRattle installed at runtime.

```sh
python -m zipapp . -m main:main -o ../echo.pyz
python -I ../echo.pyz --message "Hello, 雪"
```

## Try the Rattle source

The optional Bazel project follows the
[pinned external example](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/outside).
Use a trusted, complete upstream checkout at that revision with a compatible
compiler already at `rattle/build/rattle`. Edit `MODULE.bazel` to point
`../rattle` at the directory containing upstream's Rattle `MODULE.bazel`.
On an upstream-supported Linux host with Bazelisk as `bazel`, run inside
this directory after reviewing all build inputs. Bazelisk may download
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

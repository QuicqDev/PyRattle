# Check binary interoperability with Rattle zlib

The [fast suite](integration.md) uses Python stand-ins on POSIX and needs no
Rattle tools. The separate runner executes two trusted local files directly.
It never downloads, builds, or authenticates them.

## Build on a prepared trusted host

Use a clean checkout of `anthropics/rattle` at
`3237c1496bb7566637d2bacf51c67d8c984d4e56` with the
[upstream prerequisites](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md)
already installed. From that checkout's root, run the
[upstream zlib build](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/examples/zlib/README.md)
with Bazel 9.3.1 and the `faster` variant.

```sh
test "$(git rev-parse HEAD)" = 3237c1496bb7566637d2bacf51c67d8c984d4e56 || exit 1
cd rattle || exit 1
bazel build //examples/zlib:programs --define=variant=faster || exit 1
compress="$PWD/bazel-bin/examples/zlib/compress/compress"
decompress="$PWD/bazel-bin/examples/zlib/decompress/decompress"
```

## Run the required check

In the same shell, switch to the PyRattle checkout and activate a Python
3.10+ environment with the PyRattle wheel installed.

```sh
python -I integration/zlib_run.py --required \
    --compress "$compress" --decompress "$decompress"
```

Both paths must be absolute. If either file is omitted, missing or
non-executable, required mode fails before running either program. Omit
`--required` for a visible local skip in that case. Relative paths always
fail. Required mode also fails on skips, zero tests, errors or failures.

The runner sends Python zlib streams to Rattle and decodes Rattle streams
with Python zlib. It compares decoded bytes for empty input, all 256 byte
values and 524,289 deterministic pseudorandom bytes. The last case exceeds
the [CLI's 256 KiB read size](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/examples/zlib/cli/src/lib.rt)
even after compression. Each call has a ten-second timeout. For invalid
input the [decoder](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/examples/zlib/decompress/src/main.rt)
must emit no stdout and exit with status 2. The runner checks both the
`check=False` result and the default `subprocess.CalledProcessError`.

**Trusted-host validation is pending.** Record the upstream revision, build
variant, platform, Python version, executable paths, command and test output
when running the compiled fixtures. Stand-in results only verify the harness.

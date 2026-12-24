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
with Bazel 9.3.1 and the `faster` variant. Select the two binaries
directly. The upstream `programs` group also builds a benchmark driver,
reference program and other executables that this check never uses.

```sh
test "$(git rev-parse HEAD)" = 3237c1496bb7566637d2bacf51c67d8c984d4e56 || exit 1
cd rattle || exit 1
bazel build --announce_rc --run_validations --define=variant=faster \
    //examples/zlib/compress:compress \
    //examples/zlib/decompress:decompress || exit 1
bin=$(bazel info --define=variant=faster bazel-bin) || exit 1
compress="$bin/examples/zlib/compress/compress"
decompress="$bin/examples/zlib/decompress/decompress"
test -x "$compress" && test -x "$decompress" || exit 1
sha256sum "$compress" "$decompress" || exit 1
```

## Run the required check

Follow the [isolated execution steps](live-validation.md#isolated-execution-3-4-14-18-24-67-71).
From the reviewed PyRattle checkout, use Python 3.10+ with the verified
wheel installed. Set `compress` and `decompress` to the absolute paths of
the verified executables in the sandbox.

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
the [CLI's initial 512 KiB input buffer](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/examples/zlib/cli/src/lib.rt)
even after Python compression. The CLI grows the buffer by at least 256 MiB
when less than 256 KiB remains. Each call has a ten-second timeout. Both programs
must keep stderr empty. For an invalid header, a truncated stream and a
corrupted Adler-32 checksum, the [decoder](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/examples/zlib/decompress/src/main.rt)
must emit no stdout and exit with status 2. The runner checks both the
`check=False` result and the default `subprocess.CalledProcessError`.

**Trusted-host validation is pending.** Record the upstream revision, build
variant, platform, Python version, executable paths, command and test output
when running the compiled fixtures. Stand-in results only verify the harness.

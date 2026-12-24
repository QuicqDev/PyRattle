# Python to Rattle word count

This small end-to-end example builds a Rattle program and calls it from
Python. The caller passes one text argument to a local executable. Rattle
splits it on whitespace and prints the number of nonempty fields. Punctuation
stays attached to words. Python forwards stdout byte for byte and fails on a
nonzero exit or any stderr.

The example contains three files. `src/main.rt` is the Rattle source,
`BUILD.bazel` declares the `rattle_binary` target, and `count.py` is the Python
caller. The Rattle source uses the Rust dialect supported by the pinned
toolchain.

## Build in the upstream Bazel workspace

Start in the PyRattle repository root with a Python 3.10+ virtual environment
active. Use a trusted x86-64 Linux host with AVX2. The upstream build needs
GCC, Bazelisk installed as `bazel`, network access, about 10 GB of disk and
16 GiB of RAM. Bootstrapping needs 32 GiB of RAM, rustup, Bash 4.4+ and GNU
tools including coreutils 8.31+. Allow several hours. See the
[pinned build guide](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#building-from-source).

Run these blocks in the same Bash session. Keep the full upstream checkout so
the compiler can use its sibling AnTT and x86 model directories.

```bash
set -e
python -m pip install .
work=$(mktemp -d)
git clone https://github.com/anthropics/rattle.git "$work/upstream"
git -C "$work/upstream" checkout --detach 3237c1496bb7566637d2bacf51c67d8c984d4e56
module="$work/upstream/rattle"
(cd "$work/upstream/antt" && rustup target add x86_64-unknown-linux-musl)
(cd "$module" && ./bootstrap.sh)
```

With a compiler already bootstrapped at that revision, set `module` to the
absolute path of its `rattle/` directory and skip the clone and bootstrap.
Install PyRattle as above. Use a fresh destination for the example.

```bash
mkdir -p "$module/examples/word_count"
cp -R examples/word_count/{BUILD.bazel,src} "$module/examples/word_count/"
(cd "$module" && bazel build --announce_rc --run_validations //examples/word_count:word_count)
bin=$(cd "$module" && bazel info bazel-bin)
binary="$bin/examples/word_count/word_count"
test -x "$binary"
sha256sum "$binary"
```

`binary` is the executable path used by the Python caller. Keep the default
proof checks and validations enabled. The build checks the program under its
declared contracts. It supplies no specification that the output is the
correct word count, so the run below is the functional check.

## Run from PyRattle

Only run a binary you trust. It executes with your permissions.

```bash
python -I examples/word_count/count.py "$binary" "snow  雪 falls"
python -I examples/word_count/count.py "$binary" ""
```

Expected stdout, one line per call

```text
3
0
```

## Validate the Python caller without a compiler

The repository test uses a temporary stand-in executable with the same
argument and output contract. Run it from the PyRattle root to check argument
handling, UTF-8 text, empty input, CRLF output and failures on stderr or a
nonzero exit:

```bash
python -I -m unittest discover -s tests -p 'test_fixture_integration.py' -k word_count_caller -v
```

This test validates the Python half of the example. The build and two commands
above validate the complete path when a pinned Rattle toolchain is available.

## Licensing

The example source and build file are original and covered by
[PyRattle's MIT license](../../LICENSE). No upstream source or binaries are
vendored here. Rattle uses Apache-2.0. If redistributing upstream code or a
binary that includes it, review the pinned checkout's `LICENSE`, `NOTICE`
and `rattle/NOTICE` and include the license and applicable attribution and
third-party notices.

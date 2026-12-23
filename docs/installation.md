# Install PyRattle and choose a Rattle executable

If you already have a compiled program, install only the Python bridge.
Installing PyRattle does not install a compiler or build a Rattle program.
Version 0.1.1 can [invoke tools you supply](project.md).
Running a program gives it your permissions. Use trusted files.

## Install and check the bridge

Use Python 3.10+ and a POSIX shell. Run either block from the PyRattle
repository root so the [check script](../scripts/check_install.py) is
available. The script is separate from the wheel.

For the published 0.1.0 bridge, install the exact release in a fresh environment.

```sh
python -m venv .venv-release
.venv-release/bin/python -m pip install pyrattl==0.1.0
.venv-release/bin/python -m pip check
.venv-release/bin/python -I scripts/check_install.py --checkout
```

For the original text and JSON migration baseline, install the published 0.0.1 release.

```sh
python -m venv .venv-release
.venv-release/bin/python -m pip install pyrattl==0.0.1
.venv-release/bin/python -I scripts/check_install.py
```

For the **0.1.1 release candidate**, use a fresh environment and the
[reviewed wheel](release-readiness.md#inspect-the-exact-distributions).
Verify its SHA-256 against the approved build summary first.
The `--checkout` flag checks additional APIs in the installed package.

```sh
python -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps dist/pyrattl-0.1.1-py3-none-any.whl
.venv/bin/python -m pip check
.venv/bin/python -I scripts/check_install.py --checkout
```

For development, replace the wheel install with `.venv/bin/python -m pip install .`.
After publication, use `.venv/bin/python -m pip install pyrattl==0.1.1` in a
fresh environment. Pip may fetch releases or build dependencies. The local
wheel install and checks work offline.
Expect the installed version and module path, then successful text and
JSON round trips through a Python child. The checkout check also tests
binary I/O and file lookup. Neither check needs Rattle.

## Use an existing installation

For either package, pass the **compiled program** to `run`. Paths are
absolute or relative to Python's working directory. The bridge never
searches `PATH`. For a trusted Rattle program that echoes stdin, use the
following with your environment's Python.

```python
from pyrattl import run

print(run("/absolute/path/to/rattle-cat", input="hello\n", timeout=5).stdout)
```

For a stricter [integration check](integration.md), run
`python -I integration/run.py --required --cat /absolute/path/to/rattle-cat`
with the installed package. Supply the echo program, never the compiler.

If you need to **locate a compiler**, use the 0.1.1 installation.
Replace the path with your existing executable.

```sh
.venv/bin/python -I - /absolute/path/to/build/rattle <<'PY'
import sys
from pyrattl.toolchain import discover

report = discover(rattle=sys.argv[1])
print(report.rattle.path, report.rattle.status, report.rattle.detail)
if report.rattle.status in {"missing", "unusable"}:
    raise SystemExit(1)
if report.unsupported_host:
    raise SystemExit(report.unsupported_host)
PY
```

An executable file gives `unknown` because the pinned compiler has no
version flag. This checks file availability only. Record its revision
separately. Use `discover()` to search `PATH`, or pass `rattle=`, `antt=`
and `bazel=` paths to override individual lookups without fallback.
[Discovery](toolchain.md) runs nothing by default and does not configure
Bazel or change which program the bridge runs. Even a version query to
Bazelisk installed as `bazel` can download Bazel.
For PyRattle’s `--bazel`, use [native Bazel 9.3.1](cli.md#choose-bazel)
instead of the upstream Bazelisk launcher.

## Build Rattle from source if needed

Use this only if you need to compile programs and lack a suitable compiler.
These are the [upstream instructions][build] at
`3237c1496bb7566637d2bacf51c67d8c984d4e56`, reviewed against source.
The Python checks do not validate a bootstrap. Rattle is an unaudited
research preview. Use a trusted checkout and private build caches in an
isolated environment. Review [upstream security considerations][security].

- Upstream requires x86-64 Linux with AVX2, network access, about 10 GB
  of disk, gcc and Bazelisk installed as `bazel` (Bazel 9.3.1). Ordinary
  use calls for 16 GiB RAM.
- For bootstrap allow **32 GiB RAM and four to six hours on 12 cores**.
  Install rustup, Bash 4.4+ and GNU tools including coreutils 8.31+.
  Keep the sibling `antt/` and `x86-model/` directories intact.

Start in the root of a clean, trusted [upstream checkout][tree]. The
following opt-in commands install a Rust target, build AnTT with Cargo
and bootstrap the compiler. They can download dependencies and write
toolchain files and caches. A healthy bootstrap can be silent for an hour.

```sh
(
    set -eu
    test "$(git rev-parse HEAD)" = 3237c1496bb7566637d2bacf51c67d8c984d4e56
    cd rattle
    (cd ../antt && rustup target add x86_64-unknown-linux-musl)
    ./bootstrap.sh
    test -x build/rattle
    printf 'Compiler at %s/build/rattle\n' "$PWD"
)
```

Use the printed path for discovery. For a separate, network-capable
smoke test after bootstrap, run upstream's example from the same checkout
root. Bazelisk may fetch Bazel and Bazel may fetch dependencies.

```sh
(cd rattle && echo hello | bazel run //tests/programs/cat)
```

Expect `hello` on stdout. This builds and runs the echo program. It does
not establish compiler provenance or verify the Python caller. See the
[external project guide](external-project.md) for building your own target.

[tree]: https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56
[build]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#building-from-source
[security]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md#security-considerations

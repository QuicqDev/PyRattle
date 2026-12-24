# Developer toolchain requirements

This guide is the compatibility checklist for developing and running a
native Rattle target through PyRattle. It records the versions and host
assumptions used by this repository. The Python bridge can be used without
Rattle, AnTT or Bazel. Native Rattle support remains pending live bootstrap,
build and fixture validation.

## Supported combinations

| Component | Supported requirement | Evidence and caveat |
| --- | --- | --- |
| PyRattle bridge | CPython 3.10 through 3.15 | Tested in CI on Ubuntu 24.04 x86-64. PyRattle requires Python 3.10 or newer in package metadata. |
| Operating system | Ubuntu 24.04 on Linux x86-64 | The bridge matrix covers Ubuntu 24.04 x86-64. Native Rattle expects Linux and is outside the bridge-only claim. |
| CPU | x86-64-v3, including AVX2 | The pinned Rattle build guide requires x86-64 Linux with AVX2. BMI2 is also needed by some upstream binaries. PyRattle does not detect CPU features. |
| Rattle | Revision `3237c1496bb7566637d2bacf51c67d8c984d4e56` | Rattle has no version flag. Record the Git revision and the digest of the trusted `build/rattle` file. |
| AnTT | The AnTT built with that Rattle checkout | `antt --version` reports a version and build stamp, but this guide assumes no independent compatibility range. Record both values. |
| Bazel for PyRattle project APIs | Native Bazel 9.3.1 | This is the Rattle `.bazelversion` pin. Pass its explicit path to `Project` or the CLI. |
| Bazel for upstream bootstrap | Bazelisk installed as `bazel` | Upstream setup uses Bazelisk so it can download the pinned Bazel. Do not pass that launcher to PyRattle's project APIs unless you have reviewed the executable and its downloads. |

The native rows describe the intended reference setup. They do not claim
that a native compiler or target has passed live acceptance. See the
[support matrix](support.md) for the evidence boundary and
[upstream's machine model][machine] for the x86-64-v3 assumptions.

## Check a host before installing tools

Run these commands on the host that will build and run the target.
They do not install anything.

```sh
set -eu
uname -s -m -r
python3 --version
python3 - <<'PY'
import platform, sys
print("implementation:", platform.python_implementation())
print("machine:", platform.machine())
print("python:", sys.version.split()[0])
PY
command -v lscpu >/dev/null && lscpu | grep -E '^(Architecture|Model name|Flags):' || true
```

Continue only when the OS is Linux, the machine is `x86_64`, and Python is
CPython 3.10–3.15. On x86-64, check the CPU flags explicitly. `lscpu` should
show `avx2`; keep the complete host output with your build record. An
`x86_64` architecture string alone does not prove AVX2 or x86-64-v3 support.
If `lscpu` is unavailable, inspect `/proc/cpuinfo` on Linux:

```sh
grep -m1 '^flags' /proc/cpuinfo | tr ' ' '\n' | grep -E '^(avx2|bmi2)$' | sort -u
```

A missing flag means the host is outside the native reference setup. Do not
try to work around a failed CPU check by changing compiler options. The
bridge can still run Python-only tests on hosts outside this native setup,
but no native compatibility claim applies.

## Check the exact executables

Use explicit paths for native tools. This avoids accidentally selecting a
wrapper, a different checkout or a binary from an untrusted `PATH`.

```sh
rattle=/absolute/path/to/rattle/build/rattle
antt=/absolute/path/to/antt/target/x86_64-unknown-linux-musl/release/antt
bazel=/absolute/path/to/bazel

for tool in "$rattle" "$antt" "$bazel"; do
    test -f "$tool" && test -x "$tool"
    printf '%s  ' "$tool"
    sha256sum "$tool"
done

"$antt" --version
"$bazel" --version
```

The AnTT output should have the form `antt X.Y.Z (build STAMP)`. Native Bazel
must print `bazel 9.3.1`. A Bazelisk executable can print the same version
while downloading or selecting another binary, so check that the supplied
file is native Bazel before using it with `Project`, `build` or the CLI.
Rattle has no version option and is not executed by discovery. Record the
Rattle source revision separately:

```sh
rattle_checkout=/absolute/path/to/anthropics-rattle
(
    cd "$rattle_checkout"
    test "$(git rev-parse HEAD)" = 3237c1496bb7566637d2bacf51c67d8c984d4e56
    sha256sum rattle/build/rattle
)
```

PyRattle can inspect these paths without running them. From a checkout with
the package installed, this lookup is side-effect free by default:

```sh
python -I -m pyrattl doctor \
    --rattle "$rattle" \
    --antt "$antt" \
    --bazel "$bazel"
```

Add `--probe-versions` only after reviewing the files. Version probes execute
AnTT and Bazel, inherit the current environment, capture output in memory and
have a five-second timeout. Probing a Bazelisk launcher can download Bazel.
Discovery cannot determine the Rattle revision, CPU features, memory,
compiler provenance or proof status.

## Build the pinned Rattle toolchain

Use a clean, trusted checkout and a private workspace and cache. The build
can execute repository code, download dependencies and write toolchain files.
The upstream reference setup calls for network access, gcc, Rust via rustup,
Bash 4.4 or newer, GNU coreutils 8.31 or newer, about 10 GB of disk and
16 GiB RAM for ordinary use. Allow 32 GiB RAM and four to six hours on 12
cores for the bootstrap.

The command below is the reviewed bootstrap for the pinned revision. It
installs the AnTT target and creates `rattle/build/rattle`.

```sh
set -eu
upstream=/absolute/path/to/anthropics-rattle
(
    cd "$upstream"
    test "$(git rev-parse HEAD)" = 3237c1496bb7566637d2bacf51c67d8c984d4e56
    cd rattle
    (cd ../antt && rustup target add x86_64-unknown-linux-musl)
    ./bootstrap.sh
    test -x build/rattle
)
```

The bootstrap can be silent for an hour. After it completes, run the
upstream smoke test from the checkout root. Bazelisk may fetch Bazel and
other dependencies during this command:

```sh
(
    cd "$upstream/rattle"
    echo hello | bazel run //tests/programs/cat
)
```

This smoke test exercises the upstream build and executable only. It does
not certify the Python caller, proof evidence or a different host. For a
PyRattle project, use the native Bazel 9.3.1 path recorded above and follow
the [external project guide](external-project.md).

## Known limits

- PyRattle does not bundle Rattle, AnTT, Bazel, Rust or a C compiler.
- `discover` and `doctor` report OS and architecture mismatches only. They do
  not check AVX2, BMI2, x86-64-v3, RAM, disk, caches or source revisions.
- A successful Bazel build or Rattle proof check does not certify the Python
  bridge or the safety of a binary. Keep build, behavior and proof evidence
  separate.
- macOS, Windows, WSL, ARM hosts, other Python implementations, and other
  Rattle revisions are outside this support claim. They may work, but they
  require independent validation.

[machine]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#the-machine

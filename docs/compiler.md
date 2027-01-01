# Compile one unproved binary

`pyrattl.compiler.compile_binary` runs the explicit Rattle compiler in a
`Project`. It requires `allow_unproved=True` on every call. **All proofs are
skipped. Even safe Rattle code can corrupt memory in this mode.** Use trusted
inputs and tools only. This API cannot request verification.

## Prepare the inputs

Use the compiler and standard libraries from the same build of
[the pinned Rattle revision](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle#building-without-proofs).
The upstream bank example assumes a bootstrapped compiler at `build/rattle`
and libraries prepared separately from the Rattle workspace with

```sh
bazel build --output_groups=code //library/{core,os,access,heap,global,alloc,std}
```

Use Bash brace expansion for the command above. The pinned
[code output group](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl)
includes each interface and its code generation files. Its standard
library `.rts` files link to optimized `.rto` objects. When moving the
28 inputs to a separate directory, dereference those links. Set `prepared`
to a new absolute directory before copying.

```bash
: "${prepared:?Set prepared to a new absolute directory}"
for crate in core os access heap global alloc std; do
    mkdir -p "$prepared/$crate"
    cp -L "bazel-bin/library/$crate/$crate".{rti,rtc,rts,rtg} "$prepared/$crate/"
done
```

Supply that directory to `--library-dir` below. Keep the matching compiler with it.

From the PyRattle checkout, record the prepared libraries on the trusted
producer and check a copy against that reviewed record before the bank run.

```sh
python -I scripts/check_libraries.py "$prepared" > libraries.json
copy=$(mktemp -d) || exit 1
cp -R "$prepared/." "$copy/" || exit 1
python -I scripts/check_libraries.py "$copy" --check libraries.json
```

The checker records the bank dependency order and the seven libraries in
compiler order, with relative paths and SHA-256 digests for all 28 files.
It expects a stable copy with no symlinks at the root, crate directories
or input files. It ignores unrelated files and does not check the compiler,
source, or binary compatibility.

The Python call never runs Bazel, bootstraps tools, or discovers dependencies.
Supply the full ordered mapping of prepared standard libraries, including
transitive dependencies. Rattle gives these crates special privileges, such
as declaring intrinsics. Each `.rti` must have readable, nonempty `.rtc`,
`.rts` and `.rtg` siblings with the same stem for the default build mode.
The compiler checks binary compatibility. List the source crate's direct
dependencies separately, in order.

## Build and run

```python
from pyrattl.compiler import compile_binary
from pyrattl.project import Project

project = Project("/path/to/rattle", rattle="build/rattle", timeout=300)
names = ("core", "os", "access", "heap", "global", "alloc", "std")
result = compile_binary(
    project,
    "tests/first_programs/bank/src/main.rt",
    output="build/bank",
    crate_name="bank",
    libraries={name: f"bazel-bin/library/{name}/{name}.rti" for name in names},
    dependencies=("core", "std"),
    allow_unproved=True,
)
print(result.output, result.proofs_skipped)
print(result.program.run(timeout=5).stdout)
```

Relative paths start at the project root. Use a single `.rt` source root and
avoid commas, equals signs and line breaks in crate paths. Choose an unused
output name in a trusted, stable directory that supports hard links.
The compiler writes into a private directory. Only the validated executable
is published, without replacing existing files. Running it is a separate step.

`result.command` records the actual arguments (including the temporary output
path), working directory, exit status and raw stdout and stderr. If the compiler
exits unsuccessfully or its output cannot be published, catch
`pyrattl.compiler.CompileError` and inspect `exc.command` for the same details.
Both `result.diagnostics` and `exc.diagnostics` expose ordered
[compiler diagnostics](compiler_diagnostics.md) parsed from stderr.
Input and launch errors propagate directly, as does `subprocess.TimeoutExpired`.

Before publication, Python checks the little-endian x86-64 ELF image type,
header table bounds, segment file ranges and an entry point in executable
file data. It reads only the ELF header and a bounded program header table.
These checks catch truncation and some malformed outputs. They cannot establish
that the code is correct or safe to run. Compilation never runs the output.

## Check input identity

When you have trusted SHA-256 digests from the build that prepared the
inputs, pass them to `compile_binary` as an optional mapping, for example
`expected_sha256={"build/rattle": compiler_digest, "bazel-bin/library/core/core.rti": core_digest}`.
Keys must match actual input paths, absolute or relative to the project
root. You can include the source, compiler and each library file separately.
Use 64 lowercase hexadecimal digits per digest. An unknown path, malformed
digest or mismatch fails before compiler launch.

Use a reviewed manifest from the producer. Generating expected digests
from the files being checked would also accept stale or substituted files.
Only listed files are checked. Pin all four files for each library when
digests are available. A matching interface alone says nothing about its
companions. Keep the inputs stable throughout compilation. These checks
do not authenticate the digest provider, prevent concurrent changes or
establish binary compatibility.

## Run the bank integration check

With the wheel installed and the pinned workspace prepared as above, run
this command from the PyRattle checkout on Linux x86-64. By default the
harness creates its temporary directory in the workspace.
For a read-only source tree, pass `--scratch-dir /absolute/writable/path`.
The scratch filesystem must allow execution and hard links. The compiler
still runs with the project root as its working directory.

```sh
python -I integration/compiler_run.py \
    --root /path/to/rattle --compiler build/rattle \
    --library-dir bazel-bin/library --allow-unproved
```

**This compiles and executes unproved code.** The harness requires the
opt-in flag and checks the pinned bank source digest. The library directory
must contain `<name>/<name>.rti` and companions for the seven crates above.
Append `--sha256 build/rattle "$COMPILER_SHA256"` and repeat
`--sha256 PATH HEX` for prepared files with independently trusted digests.
Without those values the harness relies on you to supply the matching
compiler and libraries.

The check requires skipped proofs, a single published executable, a zero
exit status and byte-for-byte stdout matching the pinned bank
`expected.txt`. It removes its temporary output directory on success or
failure. Missing inputs fail the run. The fake compiler tests run separately
and cannot confirm a working Rattle toolchain.

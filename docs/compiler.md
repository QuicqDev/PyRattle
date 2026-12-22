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

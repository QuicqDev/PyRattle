# Standalone fixture checks

Run the focused check from the repository root on Linux x86-64 with CPython
3.13 (the wheel hashes target Ubuntu 24.04).

```sh
python3.13 -I scripts/check_standalone.py
```

The script creates a temporary virtual environment, installs hash-pinned
binary wheels, builds and installs the local bridge, and runs `tests/standalone`.
It fails on test errors, skips, or missing signing coverage. Direct pytest
runs without `cryptography` can skip the signing module. Signing uses
ephemeral Ed25519 keys and needs no credentials.

CI runs the standalone suite and starter template check on Python 3.13
with the installed bridge. The installed bridge's standard-library unittest
job remains separate. The bridge wheel includes neither the standalone tools
nor their test dependencies.

The suite uses synthetic inputs, mock isolation and temporary local
wheelhouses. It does not establish release approval.

The `standalone.build.word_wheel.assemble` tests use synthetic payloads and
a locally built bridge wheel in a fresh offline environment.

The unmodified [SPDX 2.3 schema](https://github.com/spdx/spdx-spec/blob/v2.3/schemas/spdx-schema.json)
from the SPDX project is vendored in `tests/standalone/data` under
[CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) with its license.

## Runtime boundaries

Use `standalone.build.word_wheel.build` for the fixture app. It packages
the manifest reader, runtime guard and console entry point and declares the
bridge dependency. It installs a generic top-level `standalone` package and
performs no ELF inspection, notice review or SBOM checks. Use separate output
directories because `build` and `assemble` produce the same wheel filename.
The fixture tests install both wheels without an index.
The guard derives pip's installed file modes from the manifest's permissions
and never repairs the executable. The package must remain unchanged between
verification and launch. The guard rejects symlinks in every path component,
including a symlinked `lib64` used to reach the installed package. Use the
physical installation path.

The Linux x86-64 adapter checks kernel-reported AVX usability for every
eligible CPU and process XMM/YMM permissions via `ARCH_GET_XCOMP_PERM`.
It rejects unavailable capability evidence, including older kernels that
lack this operation. The adapter does not measure XGETBV directly. Timeout
and nonzero-exit exceptions omit partial output, stderr and input arguments.

Use `standalone.build.reproduce.sign_rebuilds` for the two-run signing gate.
The recipe subject covers the canonical JSON input record and the wheel
subject covers the compared unsigned wheel. The payload subject must match
the compared executable and the unique regular executable wheel member with
the same basename. The caller must verify the source and SBOM digests before
signing. The run records supply neither artifact for comparison. The separate
`standalone.build.authenticate.install_verified` gate hands the installer
only the verified wheel bytes. Both operate on synthetic evidence.

# Standalone fixture checks

Run the focused check from the repository root on Linux x86-64 with CPython
3.13 (the wheel hashes target Ubuntu 24.04).

```sh
python3.13 -I scripts/check_standalone.py
```

The script creates a temporary virtual environment, installs hash-pinned
binary wheels from the package index, and runs only `tests/standalone`.
It fails on test errors, skips, or missing signing coverage. Direct pytest
runs without `cryptography` can skip the signing module. Signing uses
ephemeral Ed25519 keys and needs no credentials.

This is a separate check for local use or a dedicated CI job. The pull
request workflow does not invoke it. Keep the installed bridge's
standard-library unittest job separate. The bridge wheel includes neither
the standalone tools nor their test dependencies.

The suite uses synthetic inputs, mock isolation and temporary local
wheelhouses. It does not establish release approval.

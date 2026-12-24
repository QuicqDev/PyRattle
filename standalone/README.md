# Standalone fixture checks

From the repository root, use a fresh Python 3.13 virtual environment for
the test tools. The signing tests use ephemeral Ed25519 keys. Install
`cryptography` only in this test environment. Without it pytest skips the
signing module.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r .github/ci-requirements.txt
.venv/bin/python -m pip install --only-binary=:all: cryptography==51.0.1
.venv/bin/python -m pytest -q tests/standalone
```

The suite uses synthetic inputs, mock isolation and temporary local
wheelhouses. It does not establish release approval. Run it separately from
the installed bridge's standard-library unittest discovery. The bridge wheel
includes neither these tools nor their test dependencies.

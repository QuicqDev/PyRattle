# Contributing to pyrattl

Search [existing issues](https://github.com/QuicqDev/PyRattle/issues) before
filing a bug or proposing a feature. Discuss public API or distribution
changes early. Report vulnerabilities [privately](SECURITY.md).

## Run the tests

From the repository root with Python 3.10 or later, create a virtual environment.
The following commands use a POSIX shell.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

On Windows PowerShell activate with `.venv\Scripts\Activate.ps1`. The bridge
unit tests use the Python interpreter as a child process. They exercise the
process boundary without a Rattle compiler. Run the [quickstart](README.md#quickstart)
in the same environment. For changes involving a real executable, record
its build revision, platform and the examples you ran.

## Prepare a pull request

- Describe the observable behavior, compatibility impact and failure modes.
  Link the relevant issue and include commands and results.
- Reproduce a fix with a regression test. Exercise success and failure for
  new behavior. Update examples, documentation and the [changelog](CHANGELOG.md)
  as appropriate.
- Explain significant design decisions and trade-offs, especially what a
  proof report establishes and how executables are obtained and trusted.
- Keep workflow permissions minimal and pin third-party actions to full commit
  SHAs. Before merging, require green CI and review of public API, security
  boundary and packaging changes.

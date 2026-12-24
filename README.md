<p align="center">
  <img src="https://raw.githubusercontent.com/QuicqDev/PyRattle/main/docs/assets/pyrattle.svg" width="124" alt="PyRattle">
</p>

<h1 align="center">PyRattle</h1>

<p align="center">Call compiled <a href="https://github.com/anthropics/rattle">Rattle</a> programs from Python with UTF-8 text, bytes or JSON over standard I/O.</p>

<p align="center">
  <a href="https://pypi.org/project/pyrattl/"><img src="https://img.shields.io/pypi/v/pyrattl" alt="PyPI version"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB" alt="Python 3.10+">
  <a href="https://github.com/QuicqDev/PyRattle/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-277A62" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#call-your-rattle-program">Usage</a> ·
  <a href="https://github.com/QuicqDev/PyRattle/tree/main/examples">Examples</a> ·
  <a href="https://quicqdev.github.io/PyRattle/">Documentation</a> ·
  <a href="#guides">Guides</a> ·
  <a href="https://github.com/QuicqDev/PyRattle/blob/main/docs/troubleshooting.md">Troubleshooting</a>
</p>

## Quickstart

Install [`pyrattl`](https://pypi.org/project/pyrattl/) in a Python 3.10+ virtual
environment. The package has no third-party runtime dependencies.

```sh
python -m pip install pyrattl
```

Try both calls without building Rattle. This example uses your Python interpreter
as a child process that copies stdin to stdout.

```python
import sys
from pyrattl import run, run_json

echo = ("-X", "utf8", "-c", "import sys; sys.stdout.write(sys.stdin.read())")

result = run(sys.executable, *echo, input="Hello!\n", timeout=5)
assert result.stdout == "Hello!\n"

payload = {"items": ["雪", 42, None]}
answer = run_json(sys.executable, payload, *echo, timeout=5)
assert answer == payload
print("Text and JSON round trips passed")
```

## Call your Rattle program

Build a trusted executable separately. Each call starts a fresh process with
your permissions and passes arguments directly, without a shell. Use an absolute
path or one relative to Python’s working directory. PyRattle never searches
`PATH` for the program.

For example, if your compiled `cat` copies stdin to stdout, replace the path
below with its location.

```python
from pyrattl import run, run_json

binary = "./rattle-cat"
print(run(binary, input="Hello, Rattle!", timeout=5).stdout)
print(run_json(binary, {"values": [3, 1, 2]}, timeout=5))
```

| API | What the program receives | What Python returns |
| --- | --- | --- |
| `run(path, *args, input=text)` | UTF-8 text, or EOF if omitted | A `CompletedProcess` with text stdout and stderr |
| [`run_json(path, payload, *args)`](https://github.com/QuicqDev/PyRattle/blob/main/docs/json.md) | One UTF-8 JSON line | The single JSON document from stdout, decoded into Python |

Send diagnostics to stderr. A nonzero exit raises `subprocess.CalledProcessError`
by default. Use `run(..., check=False)` to inspect `returncode` and `stderr`.
Timeouts raise `subprocess.TimeoutExpired`. Invalid JSON raises `json.JSONDecodeError`.

### PyRattle 0.1.0 and 0.1.1

The quickstart also works with 0.0.1. To use the additions below, run `python -m pip install .` from the reviewed checkout in a
fresh virtual environment or [install the published wheel](https://github.com/QuicqDev/PyRattle/blob/main/docs/installation.md).
See the [migration guide](https://github.com/QuicqDev/PyRattle/blob/main/docs/compatibility.md)
for input validation, timeout changes and rollback steps.

- [`run_bytes`](https://github.com/QuicqDev/PyRattle/blob/main/docs/execution.md) preserves binary input and output. All three calls accept `cwd` and `env`.
- [`Program`](https://github.com/QuicqDev/PyRattle/blob/main/docs/program.md) reuses a path, arguments and timeout across fresh processes.
- [`pyrattl.toolchain.discover`](https://github.com/QuicqDev/PyRattle/blob/main/docs/toolchain.md) locates Rattle, AnTT and Bazel with optional version probes.
- [`pyrattl.asyncio_bridge`](https://github.com/QuicqDev/PyRattle/blob/main/docs/async.md) runs text, bytes and JSON calls asynchronously and reaps the direct child on cancellation.

### Try the CLI

Run [`pyrattl doctor`](https://github.com/QuicqDev/PyRattle/blob/main/docs/cli.md)
for redacted tool diagnostics. It runs no tools by default and can report
missing tools even when the Python starter works. In a new directory, try

```sh
pyrattl init demo
python -I demo/main.py --message "Hello"
```

The starter uses Python as a stand-in. The `build`, `verify` and `test`
commands require an explicit trusted Bazel path and a local target.

### Work with a trusted project

Supply a trusted workspace and explicit tool paths. Bazel can run workspace
code with your permissions. Replace the paths and labels with your own.

```python
from pyrattl import Project

project = Project("/work/demo", bazel="/opt/bin/bazel")
build = project.build("//pkg:app")
build.command.check_returncode()
print(build.executable, build.diagnostics)
print(project.test("//pkg:checks").status)
print(project.check("//pkg:app").verdict)
trial = project.check_incremental("//pkg:lib", prefix="io-read")
print(trial.command.returncode)
```

[Project](https://github.com/QuicqDev/PyRattle/blob/main/docs/project.md) runs a separate command for each operation.
A successful [build](https://github.com/QuicqDev/PyRattle/blob/main/docs/build.md), [test](https://github.com/QuicqDev/PyRattle/blob/main/docs/testing.md) or
[incremental trial](https://github.com/QuicqDev/PyRattle/blob/main/docs/incremental.md) establishes no proof verdict.
[`check`](https://github.com/QuicqDev/PyRattle/blob/main/docs/verify.md) requests the target’s default checks. Without
independent proof evidence a successful build stays
[`indeterminate`](https://github.com/QuicqDev/PyRattle/blob/main/docs/proof.md).
Use `pyrattl.incremental.IncrementalTrials` to compare a prefix against
fresh Rattle development state. The comparison reports diagnostics only.
Live validation with the pinned toolchain is pending.

[Standalone compilation](https://github.com/QuicqDev/PyRattle/blob/main/docs/compiler.md) requires an explicit `rattle`
path, prepared libraries and `allow_unproved=True`. It skips all proofs,
which can compromise memory safety. See also [compiler diagnostics](https://github.com/QuicqDev/PyRattle/blob/main/docs/compiler_diagnostics.md),
[source contracts](https://github.com/QuicqDev/PyRattle/blob/main/docs/contracts.md) and [typed adapters](https://github.com/QuicqDev/PyRattle/blob/main/docs/adapter.md).

## Compatibility

The [Python bridge](https://github.com/QuicqDev/PyRattle/blob/main/docs/support.md)
supports CPython 3.10–3.15 on Ubuntu 24.04 x86-64. Native Rattle support
is pending validation of the pinned compiler and fixtures. Check that your
host meets each executable’s OS and CPU requirements.
By default both streams are [captured in memory without a size limit](https://github.com/QuicqDev/PyRattle/blob/main/docs/resources.md).

PyRattle is an independent project. It provides no sandbox, bundled compiler
or native bindings. It does not enforce a compiler version. Verification
of a Rattle build does not cover the Python caller or the data exchange.

## Guides

- [Beginner path](https://github.com/QuicqDev/PyRattle/blob/main/docs/beginner.md)
  for the shortest Python-only introduction.

- [Build the starter project](https://github.com/QuicqDev/PyRattle/blob/main/templates/starter/README.md) with a Python stand-in or try the optional Rattle target.
- [Generate a searchable offline API reference](https://github.com/QuicqDev/PyRattle/blob/main/docs/api/README.md) for a specific source commit.
- [Count words in Rattle](https://github.com/QuicqDev/PyRattle/tree/main/examples/word_count) walks through a Python caller and a Rattle target. Compiler validation is pending.
- [Build from an external Bazel project](https://github.com/QuicqDev/PyRattle/blob/main/docs/external-project.md) covers the handoff to Python.
- [Run integration tests](https://github.com/QuicqDev/PyRattle/blob/main/docs/integration.md) with your own compiled `cat` fixture.
- [Check Python types](https://github.com/QuicqDev/PyRattle/blob/main/docs/typing.md) using a wheel built from the current checkout.
- [Maintainer documentation](https://github.com/QuicqDev/PyRattle/blob/main/docs/maintainer.md)
  collects proof, artifact, recovery and release controls.

[Changelog](https://github.com/QuicqDev/PyRattle/blob/main/CHANGELOG.md)
· [Contributing](https://github.com/QuicqDev/PyRattle/blob/main/CONTRIBUTING.md)
· [Release controls](https://github.com/QuicqDev/PyRattle/blob/main/docs/release-readiness.md#publication-and-follow-up)
· [Security](https://github.com/QuicqDev/PyRattle/blob/main/SECURITY.md)
· [MIT license](https://github.com/QuicqDev/PyRattle/blob/main/LICENSE)

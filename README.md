<p align="center">
  <img src="https://raw.githubusercontent.com/QuicqDev/PyRattle/main/docs/assets/pyrattle.svg" width="124" alt="PyRattle">
</p>

<h1 align="center">PyRattle</h1>

<p align="center">Call compiled <a href="https://github.com/anthropics/rattle">Rattle</a> programs from Python with UTF-8 text, bytes, or JSON over standard I/O.</p>

<p align="center">
  <a href="https://pypi.org/project/pyrattl/"><img src="https://img.shields.io/badge/pypi-v0.1.3-ea7233" alt="PyPI v0.1.3"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB" alt="Python 3.10+">
  <a href="https://github.com/QuicqDev/PyRattle/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-277A62" alt="MIT license"></a>
</p>

PyRattle is the Python bridge for a compiled Rattle program. It starts the
executable as a child process, sends input over standard I/O, and returns the
text, bytes, or JSON response to the Python caller. This lets a Python
application use Rattle components without native bindings or a bundled
compiler.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/QuicqDev/PyRattle/main/docs/assets/bridge-dark.png">
    <img src="https://raw.githubusercontent.com/QuicqDev/PyRattle/main/docs/assets/bridge.png" width="600" alt="The Rattle compiler and Bazel build an executable. Python uses PyRattle to send stdin and read stdout and stderr.">
  </picture>
</p>

PyRattle passes arguments directly to the executable and starts a fresh process
for each call. The executable and toolchain remain under your control.

## Quickstart

Install PyRattle in a Python 3.10 or newer environment.

```sh
python -m pip install pyrattl==0.1.3
```

Build or obtain a trusted Rattle executable, then call it by path.

```python
from pyrattl import run

result = run("./rattle-hello", input="Hello, Rattle!\n", timeout=5)
print(result.stdout)
```

The path may be absolute or relative to Python’s working directory. PyRattle
never searches `PATH` for the program.

## Usage

Use `run` for UTF-8 text, `run_bytes` for binary data, and `run_json` for one
JSON request and response.

```python
from pyrattl import run, run_bytes, run_json

binary = "./rattle-program"

text = run(binary, "--name", "Ada", input="Hello\n", timeout=5)
data = run_bytes(binary, input=b"\x00\x01", timeout=5)
payload = run_json(binary, {"items": [1, 2, 3]}, timeout=5)
```

A nonzero exit raises an error by default. Set `check=False` to inspect the
return code and diagnostics. Timeouts raise `subprocess.TimeoutExpired`.

## Documentation

The hosted documentation has the complete API reference, installation guidance,
Rattle integration examples, JSON protocol details, and troubleshooting.

- [PyRattle documentation](https://quicqdev.github.io/PyRattle/)
- [Getting started](https://quicqdev.github.io/PyRattle/markdown/start-here.md)
- [First run example](https://quicqdev.github.io/PyRattle/markdown/first-run.md)
- [API reference](https://quicqdev.github.io/PyRattle/api/)
- [Word-count Rattle example](https://github.com/QuicqDev/PyRattle/tree/main/examples/word_count)
- [Troubleshooting](https://quicqdev.github.io/PyRattle/markdown/troubleshooting.md)

<p align="center">
  <img src="https://raw.githubusercontent.com/QuicqDev/PyRattle/main/docs/assets/pyrattle.svg" width="124" alt="PyRattle">
</p>

<h1 align="center">PyRattle</h1>

<p align="center">Call compiled <a href="https://github.com/anthropics/rattle">Rattle</a> programs from Python with UTF-8 text, bytes, or JSON over standard I/O.</p>

PyRattle starts a trusted executable as a child process and provides a small
Python interface for sending input and receiving output. It has no third-party
runtime dependencies.

## Quickstart

Install PyRattle in a Python 3.10 or newer environment.

```sh
python -m pip install pyrattl
```

Point `run` at a compiled Rattle executable. The executable path is explicit,
and each call starts a fresh process.

```python
from pyrattl import run

result = run("./rattle-hello", input="Hello, Rattle!\n", timeout=5)
print(result.stdout)
```

## Usage

Use `run_json` for one JSON request and response. Use `run_bytes` when the
program exchanges binary data.

```python
from pyrattl import run, run_bytes, run_json

binary = "./rattle-program"

text = run(binary, "--name", "Ada", input="Hello\n", timeout=5)
data = run_bytes(binary, input=b"\x00\x01", timeout=5)
payload = run_json(binary, {"items": [1, 2, 3]}, timeout=5)
```

The compiled program must be available locally. See the hosted documentation
for installation details, API reference, examples, and troubleshooting.

- [PyRattle documentation](https://quicqdev.github.io/PyRattle/)
- [Getting started](https://quicqdev.github.io/PyRattle/markdown/start-here.md)
- [API reference](https://quicqdev.github.io/PyRattle/api/)
- [First run example](https://quicqdev.github.io/PyRattle/markdown/first-run.md)
- [Word-count Rattle example](https://github.com/QuicqDev/PyRattle/tree/main/examples/word_count)
- [Troubleshooting](https://quicqdev.github.io/PyRattle/markdown/troubleshooting.md)

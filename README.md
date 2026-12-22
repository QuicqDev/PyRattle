# pyrattl

Call a compiled [Rattle](https://github.com/anthropics/rattle) program from Python
using text or JSON over standard I/O. Each call starts a process. The Python
package has no third-party runtime dependencies.

## Quickstart

Install with Python 3.10 or later in a virtual environment.

```sh
python -m pip install pyrattl
```

Try both calls using your Python interpreter as an echo program. This checks
the data exchange without requiring a Rattle build.

```python
import sys
from pyrattl import run, run_json

echo = ("-X", "utf8", "-c", "import sys; sys.stdout.write(sys.stdin.read())")
result = run(sys.executable, *echo, input="Hello!\n", timeout=5)
assert result.stdout == "Hello!\n"

payload = {"items": ["雪", 42, None]}
assert run_json(sys.executable, payload, *echo, timeout=5) == payload
print("Text and JSON round trips passed")
```

## Call your Rattle program

Build a trusted executable separately using the
[Rattle guide](https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md).
Run Python where that binary can execute. Replace the example paths and inputs
below with your own. A relative path resolves from Python's working directory.
There is no search on `PATH`.

For a program that accepts a name as its first argument, use `run`.

```python
from pyrattl import run

result = run("./hello_rattle", "Alice", timeout=5)
print(result.stdout)
```

Arguments pass directly to the program without a shell. Use `input="hello"`
for UTF-8 stdin. By default the program reads EOF. Both output streams are
captured in memory. Use `check=False` with `run` to inspect `result.returncode`
and `result.stderr` after a nonzero exit.

For a program that reads one JSON line and writes one JSON document, use
`run_json`. Send diagnostics to stderr so stdout contains only the answer.

```python
from pyrattl import run_json

answer = run_json("./sort_numbers", {"values": [3, 1, 2]}, timeout=5)
```

By default, a nonzero exit raises `subprocess.CalledProcessError` with captured
stdout and stderr. Timeouts raise `subprocess.TimeoutExpired`. Invalid JSON
output raises `json.JSONDecodeError`.

## Compatibility

| Component | Requirement or limitation |
| --- | --- |
| Python | Package metadata requires Python 3.10 or later. |
| Host | Python must be able to launch the executable on the host OS and CPU. For an x86-64 Linux binary, use a compatible Linux environment, including a suitably configured WSL distribution. |
| Rattle | Bring a compiled executable. The bridge does not select or check a compiler version. |
| Data exchange | UTF-8 text on stdin, stdout and stderr. JSON calls require one request and one response per process. |

This independent package runs trusted local programs with the caller's
permissions. It provides no sandbox, compiler, native bindings or proof checks.
Any guarantees of a verified Rattle build do not extend to the Python caller
or the data exchange.

[Troubleshooting](https://github.com/QuicqDev/PyRattle/blob/main/docs/troubleshooting.md)
· [Changelog](https://github.com/QuicqDev/PyRattle/blob/main/CHANGELOG.md)
· [Contributing](https://github.com/QuicqDev/PyRattle/blob/main/CONTRIBUTING.md)
· [Security](https://github.com/QuicqDev/PyRattle/blob/main/SECURITY.md)
· [MIT license](https://github.com/QuicqDev/PyRattle/blob/main/LICENSE)

# py-rattle-bridge

Call a compiled [Rattle](https://github.com/anthropics/rattle) executable from Python.
Each call starts a process. There are no third-party runtime dependencies.

    python -m pip install py-rattle-bridge

## Text

Build your program separately using the [Rattle guide](https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md).
Run Python in an environment that can execute the resulting binary, such as x86-64 Linux or a compatible WSL distribution.

~~~python
from py_rattle import run

result = run("./hello_rattle", "Alice", timeout=5)
print(result.stdout)
~~~

Pass an absolute path or a path relative to the current directory. Arguments are
passed separately without a shell. Use input="hello" for UTF-8 stdin. By
default stdin is closed to input and output is captured in memory.
Use check=False to inspect result.returncode and result.stderr on failure.

## JSON

For a program that reads one JSON line from stdin and writes one JSON document
to stdout, send diagnostics to stderr and call it like this.

~~~python
from py_rattle import run_json

answer = run_json("./sort_numbers", {"values": [3, 1, 2]}, timeout=5)
~~~

The example executables are supplied by the caller. To try the bridge immediately
on Linux, use an echo program.

~~~python
from py_rattle import run_json

assert run_json("/bin/cat", {"value": 42}) == {"value": 42}
~~~

Nonzero exits raise subprocess.CalledProcessError with captured stdout and stderr.
Timeouts raise subprocess.TimeoutExpired. Invalid JSON output raises json.JSONDecodeError.

This independent package runs trusted local programs. It does not bundle a compiler,
load native functions, or check proofs. Any guarantees of a verified Rattle build
do not extend to the Python caller or the data exchange.

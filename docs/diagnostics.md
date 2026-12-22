# Troubleshooting native signal exits

Pass the original Python subprocess return code to
`pyrattl.diagnostics.explain_signal`. On POSIX, a negative code means a
signal terminated the direct child. The helper returns a short explanation
with the signal number and, when Python knows it, its name. It returns
`None` for zero, positive codes and all non-POSIX results. A shell may
report 132 for a signal, but a program can also exit with 132. Pass the
code unchanged.

For a trusted executable, use synthetic input and report only the code
and the optional hint. This example keeps arguments and both captured
streams out of the report, even when stderr contains invalid UTF-8.

```python
from pyrattl import run_bytes
from pyrattl.diagnostics import explain_signal

result = run_bytes("./hello_rattle", input=b"test\n", check=False, timeout=5)
if result.returncode:
    print("Return code", result.returncode)
    hint = explain_signal(result.returncode)
    if hint:
        print(hint)
```

With the default checking behavior, catch `subprocess.CalledProcessError`
and pass `exc.returncode` to the same helper. The original exception and
captured output remain available. Inspect stderr locally and redact sensitive
data before sharing. See [troubleshooting](troubleshooting.md) for launch
errors and timeouts.

## What to check

A signal alone cannot establish the cause. These checks apply to Rattle
revision `3237c149`.

- **SIGILL** can accompany a panic, sometimes without a message on stderr.
  Also compare the binary's target with the CPU features exposed inside
  the host or VM. The [machine assumptions](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#the-machine)
  include x86-64-v3. See [upstream #257](https://github.com/anthropics/rattle/issues/257)
  for an example involving an older CPU.
- **SIGTRAP** can accompany a silent stack overflow. Check recursion depth
  and stack usage. The [panic guide](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md#panics-abort)
  describes both signals.

# Calling a JSON program as a typed function

From the repository root with PyRattle installed, try the
[byte-count v1](protocol.md) adapter with the Python reference.

```python
import sys
from pyrattl import Program
from pyrattl.adapter import Adapter, byte_count_v1

reference = Program(sys.executable, "-I", "protocol/reference.py", timeout=5)
count: Adapter[str, int] = byte_count_v1(reference)
assert count("雪🙂") == 7
```

To call the matching [Rattle example](../protocol/main.rt) after building
and verifying it as described in the [protocol guide](protocol.md), use
the trusted binary's path in place of the reference command.

```python
count = byte_count_v1(Program("/absolute/path/to/byte_count", timeout=5))
assert count("雪🙂") == 7
```

The Rattle example remains uncompiled and unverified against upstream
`3237c1496bb7566637d2bacf51c67d8c984d4e56`.

The v1 adapter uses `Program.run_bytes` to check both output streams.
Before launching a fresh process it checks for an exact `str`, valid UTF-8
and a request of at most 4,096 bytes including JSON escapes, spacing and
one LF. It computes the expected UTF-8 byte count and compares stdout
byte for byte with the ASCII line `[1, "ok", count]` followed by one LF.
Stderr must be empty. Protocol errors and mismatches raise `ValueError`.
Process failures, timeouts and configured capture limits propagate from
the bridge.

## Defining another unary call

Construct `Adapter(program, argument_type, return_type, encode=..., decode=...)`.
Pass the two annotations explicitly as built-in `str`, `int` or `bool` types.
Unsupported annotations such as unions, containers and forward references
raise `TypeError` at construction. Arguments and decoded results must match
their declared types exactly, so a boolean cannot stand in for an integer.
A mismatch raises `TypeError`.

The generic adapter uses `Program.run_json`. Supply trusted Python functions for both codecs. `encode(argument)` validates
domain constraints and builds the JSON payload. `decode(argument, reply)`
receives the original argument and an untrusted decoded object. Check the
protocol version, response structure and values before returning a result.
The adapter infers no wire format from Python or Rattle signatures.

Run the independent adapter tests with
`python -m unittest discover -s tests -p test_adapter.py -v`.

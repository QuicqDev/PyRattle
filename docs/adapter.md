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

## Replay the adapter tests

From the repository root with PyRattle installed, run the Python-only suite.
Default discovery requires no Rattle executable.

```sh
python -I -m unittest discover -s tests -p test_adapter.py -v
```

After following the [protocol build instructions](protocol.md#replay-the-same-cases),
pass the absolute path of a trusted executable explicitly. This runs local
code with your permissions. The runner checks the path, but cannot establish
the executable’s provenance.

```sh
python -I tests/test_adapter.py --binary "${binary:?set binary to the trusted byte_count path}"
```

The runner sends every [shared fixture](../protocol/fixtures.json) verbatim
to both programs and checks stdout bytes, empty stderr and exit status.
It also sends invalid UTF-8 and a 4,097-byte request. For valid fixtures,
it compares typed calls against the Python reference and expected count.
The adapter serializes the decoded text again, so this exercises different
framing from fixtures with CRLF or Unicode escapes. The suite also checks
a 4,096-byte typed request and rejects invalid arguments before launch.

A missing or unusable binary, timeout, nonzero exit, protocol mismatch
or skipped test fails the command. There is no fallback to a reference-only run when
`--binary` is supplied. Passing the tests establishes agreement on these
cases only.

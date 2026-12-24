# Developer guide

Build a Python client that asks another process how many UTF-8 bytes a
string occupies. Run the same request on two versions of PyRattle, see how
a request can fail even when the process succeeds, then turn the exchange
into a typed function with output limits.

The child is the repository's [Python reference](../protocol/reference.py).
You can complete every step without Rattle or Bazel. The Python bridge
supports CPython 3.10–3.15 on Ubuntu 24.04 x86-64. Native support is
pending. See the [support matrix](support.md) for the evidence behind
each combination.

For a first call without a checkout, see [Start here](start-here.md).
For automated work, see the [agent guide](agents.md).

For the complete native setup and host checks, see the [toolchain requirements](toolchain-requirements.md).

## 1. Install the two versions side by side

Use a POSIX shell at the root of a trusted PyRattle checkout. Keep that
working directory throughout. Use fresh environment names and a Python
interpreter with `venv` and pip. The distribution and import are both
spelled `pyrattl`. Pip may download packages and build dependencies.

**Published on PyPI · 0.1.0** includes the text, JSON and bridge APIs used below. Version 0.0.1 remains available as the migration baseline.

```sh
python -m venv .venv-release
.venv-release/bin/python -m pip install pyrattl==0.0.1
.venv-release/bin/python -I scripts/check_install.py
```

**Current checkout · 0.1.1** adds binary I/O, reusable configuration,
capture limits, typed adapters, asynchronous calls and project tools.
Install the local source with the dot in the second command.

```sh
python -m venv .venv-dev
.venv-dev/bin/python -m pip install .
.venv-dev/bin/python -I scripts/check_install.py --checkout
```

Check the first line from each script for the expected version and a
module path under the corresponding environment. Both should print
`Text and JSON round trips passed`. The checkout also prints
`Program, binary round trip and local file lookup passed`. Each command
names its interpreter explicitly, so you can leave both environments
inactive. For a specific wheel, follow the [installation guide](installation.md).

## 2. Send one request and inspect the reply

The [byte-count protocol](protocol.md) takes a version number and a
string. The reference reads a JSON line from standard input, waits for
EOF and writes one JSON document to standard output. PyRattle handles
the pipes. Your client decides whether the reply means success.

```sh
(
for py in .venv-release/bin/python .venv-dev/bin/python; do
    "$py" -I - <<'PY' || exit 1
import sys
from importlib.metadata import version
from pyrattl import run_json

def request(frame):
    return run_json(sys.executable, frame, "-I", "protocol/reference.py", timeout=5)

text = "雪🙂"
reply = request([1, text])
assert reply == [1, "ok", len(text.encode("utf-8"))]
print(version("pyrattl"), reply)

error = request([2, text])
assert error == [1, "error", "invalid_request"]
print("unknown version:", error)
PY
done
)
```

Expected output

```text
0.0.1 [1, 'ok', 7]
unknown version: [1, 'error', 'invalid_request']
0.1.1 [1, 'ok', 7]
unknown version: [1, 'error', 'invalid_request']
```

The two characters take three and four bytes respectively. The second
call deliberately sends version 2. The child exits zero because it
successfully handled the request, yet the reply reports an application
error. Check the version, shape, types and status before using a result.
The assertions above are test checks. Use explicit validation in production
because Python can disable assertions.

## 3. Give your application a typed function

On the checkout, [Program](program.md) keeps the command and limits
together. Each call still starts a fresh process. The
[byte-count adapter](adapter.md) checks the request size, exact reply
bytes, empty stderr and expected count. The protocol allows at most 32
bytes of stdout. Give stderr a separate budget for diagnosing failures.

```sh
.venv-dev/bin/python -I - <<'PY'
import sys
from pathlib import Path
from pyrattl import OutputLimitExceeded, Program
from pyrattl.adapter import Adapter, byte_count_v1

reference = Path("protocol/reference.py").resolve(strict=True)
program = Program(
    sys.executable, "-I", str(reference),
    timeout=5, stdout_limit=32, stderr_limit=1024,
)
count: Adapter[str, int] = byte_count_v1(program)
for text in ("", "hello", "雪🙂"):
    print(repr(text), count(text))

try:
    program.run_json([1, "hello"], stdout_limit=1)
except OutputLimitExceeded as exc:
    print(exc.stream, "exceeded", exc.limit, "byte")
else:
    raise RuntimeError("expected the one-byte limit to stop the call")
PY
```

Expected output

```text
'' 0
'hello' 5
'雪🙂' 7
stdout exceeded 1 byte
```

The last call overrides the limit for one request. Overflow stops the
direct child and raises before JSON parsing. No partial result is returned.
A timeout alone leaves memory use unbounded. Set limits on both streams,
bound inputs separately and use an external supervisor if you need to
control descendants. See [resource limits](resources.md).

## 4. Choose the boundary for your own application

| Need | API | What to check |
| --- | --- | --- |
| Text on either version | [`run`](execution.md) | Read `stdout`, `stderr` and `returncode` on the completed process. UTF-8 text converts CRLF and lone CR to LF. |
| One JSON exchange on either version | [`run_json`](json.md) | Send the payload before the child arguments. Keep logs on stderr. Successful calls return only the decoded value. |
| Exact bytes on the checkout | [`run_bytes`](execution.md) | Pass bytes and compare bytes when newlines, NUL or non-UTF-8 data matter. |
| Concurrent requests on the checkout | [`pyrattl.asyncio_bridge`](async.md) | Await each call and bound concurrency. Each in-flight call owns a child and buffers. |
| A domain-specific interface on the checkout | [`Adapter`](adapter.md) | Supply codecs that validate your own protocol. See [typing](typing.md) and the [API reference](api/README.md). |

To integrate an existing byte-count v1 executable, replace the `Program`
construction in step 3 with the following, using your reviewed binary's
absolute path. Keep the adapter and run the same checks. This is an
optional native integration step.

```python
program = Program(
    "/absolute/path/to/byte_count",
    timeout=5, stdout_limit=32, stderr_limit=1024,
)
```

Pass arguments separately. PyRattle does no shell expansion or `PATH`
lookup. A relative executable path resolves when you construct `Program`
or when you call a standalone function. The child inherits your permissions
and, by default, your environment. Review the executable and its inputs.
Keep secrets out of arguments, logs and captured exceptions.

### Diagnose a failed call

- **`ImportError` for `Program`** — Repeat the checkout install check and inspect its module path.
- **`FileNotFoundError` or `PermissionError`** — Verify the executable path and execute permission as the calling user.
- **`subprocess.CalledProcessError`** — Inspect the exit code and sanitized stderr. JSON calls check exit status before parsing the reply.
- **`UnicodeDecodeError` or `json.JSONDecodeError`** — Check both streams for UTF-8 and stdout for exactly one document. Use byte capture to inspect framing.
- **`subprocess.TimeoutExpired` or `OutputLimitExceeded`** — Check input size, EOF handling and output volume before raising limits. Retry only if repeating the operation is safe.

See [Handling errors in Python](errors.md) for runnable examples,
[troubleshooting](troubleshooting.md) for launch failures and
[signal diagnostics](diagnostics.md) for abnormal exits.

## 5. Verify an upgrade or native integration

Replay the published examples on both installations and the adapter
fixtures on the checkout. These tests use local stand-ins and Linux
`/bin/cat`. Use an executable temporary directory.

```sh
(
for py in .venv-release/bin/python .venv-dev/bin/python; do
    "$py" -I -m unittest discover -s tests -p test_migration.py -v || exit 1
done
.venv-dev/bin/python -I -m unittest discover -s tests -p test_adapter.py -v
)
```

Expect three successful runs ending in `OK` with no skips. Keep the
published environment until your application tests pass. To roll back,
restore the original imports and calls and select that environment again.
Both versions reject non-finite JSON inputs before launch. Review the
[compatibility policy](compatibility.md) for timeout differences, removal
windows and release checks.

For a native rollout, keep three kinds of evidence separate.

1. **Build.** Review the [toolchain](toolchain.md) and workspace first.
   [Project](project.md) and the [CLI](cli.md) can run workspace code.
   Record the [build artifacts](artifacts.md), revision and binary digest.
2. **Behavior.** Replay the [protocol fixtures](adapter.md#replay-the-adapter-tests)
   against the exact trusted binary. Record the host and results using the
   [integration guide](integration.md). The Python checks above establish
   only the bridge and reference behavior.
3. **Proof.** [Verification](verify.md) requests build checks. A successful
   build or passing tests can still leave the [proof verdict](proof.md)
   indeterminate. Inspect the evidence and [assumptions](assumptions.md)
   for that invocation. [Standalone compilation](compiler.md) skips proofs.
   Keep the [security boundaries](security-review.md) in place regardless
   of the verdict.

# Byte-count protocol v1

This optional example lets a Python caller and a Rattle executable agree on
exact bytes for a single exchange. The [general JSON bridge](json.md) remains
unchanged. It applies neither this schema nor these size limits.

From the repository root with PyRattle installed, run the
[Python reference](../protocol/reference.py) as a child process.

```python
import sys
from pyrattl import run_json

reply = run_json(sys.executable, [1, "雪🙂"], "-I", "protocol/reference.py", timeout=5)
assert reply == [1, "ok", 7]
```

## One process per request

Send exactly one UTF-8 JSON array followed by LF or CRLF and close stdin.
Include the terminator in the **4,096-byte** request limit. Read until EOF
or byte 4,097, whichever comes first. A short, nonempty read never finishes
a frame. A receiver can buffer these bytes before decoding so a read boundary
inside a character or escape has no effect.

The request is `[1, text]`. The first element must be the integer token
`1`. The second must be a JSON string. Only spaces and horizontal tabs are
allowed around the array and between tokens. Reject a BOM, additional
fields, raw CR or LF anywhere except the terminator, and any trailing bytes.

Decode strict UTF-8 and JSON escapes before counting. Accept Unicode scalar
values U+0000 through U+10FFFF excluding U+D800 through U+DFFF. A high and
low surrogate escape pair represents one supplementary character. Reject
unpaired surrogates and unescaped control characters U+0000 through U+001F.
Preserve every scalar without normalization. For example, `"é"` counts as
2 bytes, `"e\u0301"` as 3, and `"\n"` as 1.

## Responses and errors

Write exactly one of these ASCII lines to stdout with the spacing shown,
followed by one LF and EOF. Leave stderr empty and exit zero. The longest
response is **32 bytes** including LF. Apply the rows in order.

| Condition | Response before LF |
| --- | --- |
| More than 4,096 bytes, even if malformed | `[1, "error", "too_large"]` |
| Any other invalid input, including unknown versions, empty or incomplete EOF | `[1, "error", "invalid_request"]` |
| Valid request | `[1, "ok", count]` |

`count` is the UTF-8 byte length of the decoded string, a decimal integer
from 0 through 4,089 inclusive (the shortest framing uses seven bytes).
Use no sign or redundant leading zeros. Version and count are the only
numeric fields. Booleans, fractions, exponents, NaN and infinities are
invalid in those positions.

A protocol error is ordinary response data. On a process or I/O failure,
use a nonzero exit and send any diagnostics to stderr. Discard any partial
reply. With decodable streams, `run_json` raises `CalledProcessError` for
a nonzero exit. Use `run_bytes` to check exact framing. A timeout remains
important if a peer never closes its stream.

## Replay the same cases

[fixtures.json](../protocol/fixtures.json) is an array of named cases.
JSON-decode the file once, UTF-8 encode each `stdin` and `stdout` string
verbatim (terminators included), and compare stdout bytes and the integer
`exit` status. The [test runner](../tests/test_protocol.py) also exercises
invalid UTF-8 and the size boundary directly with bytes.

```sh
python -I -m unittest discover -s tests -p test_protocol.py -v
```

The original [Rattle example](../protocol/main.rt) uses the Rust dialect.
**Uncompiled and unverified.** The implementation follows the pinned
[stdin implementation][stdin] and [Read trait][read] at
`3237c1496bb7566637d2bacf51c67d8c984d4e56`. It parses only the v1 grammar.
There is no functional correctness proof.

For a build in an already prepared upstream workspace, set `module` to
its absolute `rattle/` directory as in the [word count guide](../examples/word_count/README.md).
Use a writable disposable build checkout with a fresh destination. Run from
the PyRattle root. The [build target](../protocol/BUILD.bazel) uses the
pinned [binary rule][binary] with its default `src/main.rt` entry point.
These build commands are untested.

```sh
set -e
dest="${module:?}/examples/byte_count"
mkdir "$dest"
mkdir "$dest/src"
cp protocol/main.rt "$dest/src/main.rt"
cp protocol/BUILD.bazel "$dest/BUILD.bazel"
sha256sum "$dest/BUILD.bazel" "$dest/src/main.rt" protocol/fixtures.json protocol/reference.py
(cd "$module" && bazel build --announce_rc //examples/byte_count:byte_count)
bin=$(cd "$module" && bazel info bazel-bin)
binary="$bin/examples/byte_count/byte_count"
test -x "$binary"
sha256sum "$binary"
```

Use the same verified artifact for [all three live checks](live-validation.md).
In the isolated execution environment set `binary` to its trusted absolute
path and run from the reviewed PyRattle root with the wheel installed.

```bash
set -e
python -I tests/test_protocol.py --binary "${binary:?}"
python -I tests/test_adapter.py --binary "$binary"
python -I protocol/fragmentation/check.py --protocol protocol --rattle "$binary" --show-reads
```

[stdin]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/library/std/src/io/input.rt
[read]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/library/std/src/io/read.rt
[binary]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L463-L480

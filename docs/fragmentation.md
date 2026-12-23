# Short reads in protocol v1

Run the independent tests from the repository root.

```sh
python -I -m unittest discover -s tests -p test_fragmentation.py -v
```

The tests use a small Python stand-in. A deliberately broken version decodes
each chunk independently with replacement characters. It passes the unsplit
case and changes the byte count when a character spans reads. Another test
changes only the exit code. On Linux with strace the suite also exercises
the executable adapter with a Python child and checks for packet truncation.

## Run against the shared fixtures

The checked-in [protocol directory](../protocol/) contains the #23
`reference.py` and `fixtures.json`. Use the same absolute path to the
[verified byte-count executable](protocol.md#replay-the-same-cases)
as the [typed adapter](adapter.md).
Use only trusted files. The command runs Python code from that directory.

```sh
python -I protocol/fragmentation/check.py --protocol protocol
python -I protocol/fragmentation/check.py --protocol protocol --rattle "${binary:?}" --show-reads
```

The first command reports Rattle as skipped. The second requires Linux,
strace with permission to trace the child, and a single process reading
stdin with `read(0, ...)`. Each executable run has a five-second timeout.
Save the command output and check the exit status. With `--show-reads`
each traced run prints its input bytes, observed read sizes including EOF,
and exit status. For example, `reads=[5, 10, 0]` means two reads followed
by EOF. A partial log does not establish success. Require both final
summaries (13 probes per implementation with the current fixtures), zero
exit and empty child stderr. A missing tracer, blocked tracing, unexpected
read lengths or missing short successful shared cases fail the run.
Live validation against the compiled Rattle fixture remains outstanding.

## What the checks establish

For each short successful shared example and the probes below, the harness
checks the unsplit result against the expected JSON and exit code. It then
compares every two-way byte split and the bytewise schedule with that baseline.
The comparison requires UTF-8 JSON ending in LF and ignores JSON formatting.
The 128-byte probe cap bounds subprocess launches and queued packets. The
protocol's 4096-byte limit is a separate concern.

- `[1, "雪🙂"]` with LF or CRLF should return `[1, "ok", 7]` and exit zero.
  Splits cover both multibyte characters, JSON delimiters and CR followed by LF.
- EOF on empty input, inside either character, before the closing bracket,
  or after the bracket without LF should return
  `[1, "error", "invalid_request"]` and exit zero.

The Python adapter records each bounded read through EOF. For executables,
separate pipe writes could coalesce. Following
[upstream #1662](https://github.com/anthropics/rattle/issues/1662), the
adapter queues one Unix sequenced packet per chunk and shuts down the write
side. It checks the lengths that strace observed, including the final zero.
A buffer smaller than a packet can discard bytes, so a trace mismatch fails
the check even if the response looks correct. The pinned
[Rattle host sample](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/driver/tests/programs/samples/host/src/io.rt)
uses this read syscall. These finite cases cannot establish independence
from every possible read schedule.

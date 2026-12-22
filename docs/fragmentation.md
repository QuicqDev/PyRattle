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

With [#23](https://github.com/QuicqDev/PyRattle/issues/23) available, point
`--protocol` at its directory containing `reference.py` and `fixtures.json`.
Use only trusted files. The command runs Python code from that directory.
Add a trusted compiled v1 Rattle executable to check both implementations.

```sh
python -I protocol/fragmentation/check.py --protocol protocol
python -I protocol/fragmentation/check.py --protocol protocol --rattle /absolute/path/to/v1
```

The first command reports Rattle as skipped. The second requires Linux,
strace with permission to trace the child, and a single process reading
stdin with `read(0, ...)`. Each executable run has a five-second timeout.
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

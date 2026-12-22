# One process per request

This benchmark measures a synchronous round trip through the public
`pyrattl` APIs to a trusted local `/usr/bin/cat`. The child copies stdin
to stdout and exits. Timings include process startup and exit, pipe I/O,
capture and Python conversions. They do not isolate process creation cost.
No Rattle compiler or program runs here. These numbers say nothing about
Rattle performance.

## Reproduce

Use Linux, Python 3.10+ with venv and pip, and a trusted GNU coreutils
installation at the path above. From the repository root, use a fresh
environment and install the wheel built from the checkout.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-deps .
.venv/bin/python -VV
/usr/bin/cat --version
uname -srmo
lscpu
free -h
uptime
.venv/bin/python -I benchmarks/roundtrip.py
```

The script prints a Markdown table. Each row uses a fresh Python worker
with a 60 s timeout. Workers run sequentially in table order. Each makes
five warm-up calls, 100 timed calls and one separate memory probe. Each
call launches one child with a 5 s subprocess timeout. The full run
starts 1,272 echo processes, one at a time, with at most 1 MiB in each
direction per call. These bounds depend on the trusted echo behavior.
The bridge captures output without a byte limit.

## Method

- A short message, 4 KiB, 64 KiB and 1 MiB exercise increasing transfer
  sizes. Bytes count the exact request on the wire, including the LF.
  All modes send the same ASCII JSON object with one `data` string of
  repeated `x` characters. Text (`run`) starts with a string, binary
  (`run_bytes`) with bytes and JSON (`run_json`) with a dictionary.
  Only JSON includes serialization and parsing. Nested objects, Unicode
  and application processing could give different results.
- `perf_counter_ns` measures each call through retrieval of the response.
  Payload preparation and equality checks are outside the timer. A mismatch,
  process failure or timeout stops the run. p50 is the median, p95 and p99
  use nearest ranks, and Max is the slowest timed call. Calls/s divides 100
  by the sum of timed seconds. MiB/s counts request bytes once per round
  trip, excluding the equally sized response.
- RSS is the Linux worker's peak resident set (`ru_maxrss`) through the
  timed loop, including interpreter, imports, preparation and warm-ups.
  Peak is the maximum Python allocation tracked by `tracemalloc` during
  one additional call with the input already prepared. Both are in KiB.
  They measure different things and should not be added. Neither includes
  child RSS or kernel pipe buffers.

## Recorded run

Measured 2026-12-22 at 16:51 UTC with the installed `pyrattl` 0.0.1
wheel from `7b5ffa8c672517c6ebe1193bf31ad47db1958c72`, Anaconda CPython
3.13.5 (GCC 11.2.0) and GNU coreutils 8.32. The KVM guest reported
AMD EPYC 7R13, 8 logical CPUs (4 cores, 2 threads each), 15.2 GiB RAM,
Amazon Linux 2023.9.20250929 and kernel 6.1.153-175.280.amzn2023.x86_64.

This was one pass on a shared host without CPU pinning or control over
other workloads. About 6.5 GiB RAM was available and 4.9 GiB swap was
in use at the start. One-minute load average rose from 1.56 to 1.67.
Scheduling and memory pressure can affect the timings. With 100 samples,
p99 is just the second slowest call. Treat small differences and tail
latencies as observations from this run, not stable thresholds.

| Bytes | API | p50 ms | p95 ms | p99 ms | Max ms | Calls/s | MiB/s | RSS KiB | Peak KiB |
|---:|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| 64 | text | 2.039 | 2.198 | 2.233 | 2.311 | 488.7 | 0.030 | 13540 | 64.2 |
| 64 | json | 2.076 | 2.218 | 2.247 | 2.267 | 481.8 | 0.029 | 13580 | 64.4 |
| 64 | binary | 2.089 | 2.321 | 3.284 | 3.349 | 472.7 | 0.029 | 13532 | 62.6 |
| 4096 | text | 2.032 | 2.262 | 2.374 | 3.488 | 478.9 | 1.871 | 13592 | 64.3 |
| 4096 | json | 2.180 | 2.430 | 3.344 | 3.880 | 450.7 | 1.760 | 13908 | 72.4 |
| 4096 | binary | 2.040 | 2.200 | 2.303 | 3.238 | 486.1 | 1.899 | 13532 | 62.6 |
| 65536 | text | 2.189 | 2.353 | 2.424 | 2.466 | 454.9 | 28.428 | 14164 | 260.2 |
| 65536 | json | 2.530 | 3.041 | 3.158 | 3.185 | 381.8 | 23.864 | 14188 | 388.3 |
| 65536 | binary | 2.089 | 2.216 | 2.256 | 2.322 | 477.2 | 29.826 | 13752 | 130.6 |
| 1048576 | text | 5.490 | 7.399 | 11.328 | 18.454 | 170.9 | 170.882 | 19032 | 4103.7 |
| 1048576 | json | 9.765 | 10.320 | 10.611 | 10.646 | 101.9 | 101.916 | 21088 | 6151.6 |
| 1048576 | binary | 3.630 | 4.120 | 4.272 | 4.325 | 272.1 | 272.087 | 16964 | 2074.2 |

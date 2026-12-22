# Should PyRattle keep a worker alive?

**Recommendation pending maintainer confirmation.** Keep one process per call. Reusing a trusted echo process reduced the
average cost per exchange in a batch of 32 on this host. A single exchange
showed little separation. The experiment establishes a reason to investigate
frequent small calls, but gives us no evidence about the cost of a real
application, retained state or long-lived memory use. No Rattle code ran.

The current [execution API](execution.md) gives each call its own EOF, exit
status and diagnostics. The [v1 byte-count example](protocol.md) needs EOF
to reject trailing bytes. Keeping stdin open could leave both sides waiting.
Even the pinned upstream [cat example][cat] just copies chunks until EOF.
Its reads can split or combine messages and its exit status covers the whole
stream. Reusing a process would require an explicitly supported protocol.

Revisit an opt-in API when a trusted, framed application demonstrates a
material end-to-end benefit against its own latency or throughput target.
Include cold starts, idle periods, restarts, memory growth and state isolation
between requests in that evaluation.

## Reproduce the comparison

On Linux with Python 3.10+, pip, venv, GNU timeout and a trusted GNU
`/usr/bin/cat`, run from the repository root in a fresh environment.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-deps .
.venv/bin/python -VV
/usr/bin/cat --version
uname -srmo
lscpu
free -h
uptime
timeout 60 .venv/bin/python -I benchmarks/workers/compare.py
uptime
.venv/bin/python -I -m unittest discover -s benchmarks/workers -t benchmarks -v
```

The [experiment](../benchmarks/workers/compare.py) sends identical binary
frames in each mode. Each starts with a four-byte big-endian sequence
number followed by ASCII x padding. Only one request is outstanding.
The caller knows the exact echo length and checks every byte.

- `one_shot` calls `pyrattl.run_bytes` once per frame.
- `persistent` starts one subprocess per batch, reads each echo before
  writing again, closes stdin and checks the final exit and streams.
  It uses nonblocking writes and a readiness check on Linux pipes.
- Each size and batch length gets one warm-up batch per mode and nine
  measured pairs, alternating which mode runs first. The timer
  (`perf_counter_ns`) includes startup, I/O, validation and shutdown.
  Inputs are prepared beforehand. Each observation is elapsed batch time
  divided by its call count. The range describes nine batch averages,
  not individual request latencies. Different Python I/O and wait paths
  also affect the comparison.
- A complete run starts 660 one-shot and 40 persistent children sequentially.
  Frames are at most 4,096 bytes. The timeout is five seconds per one-shot
  call, persistent exchange or shutdown wait, plus the outer 60-second
  command limit. The first error stops the run. Output bounds depend on
  the trusted echo. The experiment assumes empty stderr and no descendants.

### Recorded run

2026-12-22 18:42 UTC, installed pyrattl 0.0.1 wheel built from
`d1f147375f307a00e01d564eb4c4ea13059c56a5`, CPython 3.10.20, GNU
coreutils 8.32, Linux 6.1.153-175.280.amzn2023.x86_64, AMD EPYC 7R13,
8 logical CPUs, 15 GiB RAM. On this shared host 5.3 GiB was available
and 4.9 GiB swap was in use. One-minute load rose from 4.51 to 4.87.
The wide ranges warrant repeating the run on the intended deployment host.

| Bytes | Calls | Mode | Min ms | Median ms | Max ms |
| ---: | ---: | :--- | ---: | ---: | ---: |
| 64 | 1 | one_shot | 2.110 | 2.300 | 2.930 |
| 64 | 1 | persistent | 2.049 | 2.251 | 2.651 |
| 64 | 32 | one_shot | 2.766 | 4.201 | 6.247 |
| 64 | 32 | persistent | 0.091 | 0.105 | 0.125 |
| 4096 | 1 | one_shot | 2.420 | 2.982 | 20.936 |
| 4096 | 1 | persistent | 2.245 | 2.747 | 9.690 |
| 4096 | 32 | one_shot | 2.802 | 6.990 | 9.038 |
| 4096 | 32 | persistent | 0.092 | 0.153 | 0.454 |

## Recovery rules for a future opt-in worker

**Never replay automatically.** A child can commit an external change and
die before the reply arrives. A missing reply leaves the outcome unknown.
Only the caller can reconcile the effect and decide whether to submit a
new request. Killing the child cannot roll back its work.

1. **Ordering and backpressure.** Admit one request at a time with no
   internal queue. Reject concurrent submissions as busy before writing.
   Bound frame sizes before allocation, drain stderr concurrently with
   a cap, and require a version, length and matching request ID on each
   reply. Complete a request only after validating the entire reply.
2. **Cancellation and deadlines.** Before the first write attempt, report
   unsent. From that attempt onward, treat cancellation, timeout or a
   transport failure before a valid reply as an unknown outcome. Discard
   partial data and retire the worker so late replies cannot cross calls.
3. **Crash or protocol failure.** On unexpected EOF, a malformed or
   mismatched reply, or an exceeded output limit, fail the active call,
   close pipes and reap the child. Preserve completed results. A fresh
   process may serve only a new explicit submission. Assume all in-memory
   session state was lost and surface the failure to the caller.
4. **Shutdown.** Stop admission, allow the active request to finish within
   the shutdown deadline, close stdin and check for clean exit. On expiry,
   terminate, escalate to kill after a bounded grace period and reap.
   Report cleanup failures separately. Repeated close calls are harmless.

These are proposed requirements for a future worker API. The [fixture tests](../benchmarks/workers/test_compare.py)
cover the narrower experiment, including ordered echoes, EOF shutdown,
stalls, incorrect or extra bytes, bad exit and a crash after appending to
a temporary log. The log must contain the first request exactly once and
no later request. The experiment adds no public worker API.

[cat]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/programs/cat/src/main.rt

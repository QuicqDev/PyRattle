# Investigate bridge regressions before release

Use the [round-trip benchmark](../benchmarks/README.md) to compare installed
wheels on Linux. It starts a fresh GNU `/usr/bin/cat` for every request.
Results include subprocess startup, transfer and conversion. They measure
neither the Rattle compiler nor a compiled Rattle program.

## Alert thresholds

On 2026-12-23 the maintainer adopted these thresholds for
[#34](https://github.com/QuicqDev/PyRattle/issues/34). An alert calls for
investigation before release. It does not automatically block a release
or establish a performance guarantee.

For each of the 12 size/API combinations, compare the median of three
complete runs with the corresponding reference median. Use the printed
precision. A change exactly at a limit is within budget.

| Metric | Alert when candidate exceeds the following change |
|---|---|
| p50 latency | More than 25% higher |
| Calls/s | More than 20% lower |
| Worker peak RSS | More than 10% higher |
| Traced peak allocation | More than 10% higher |

In the three reference runs,
p50 was at most 16% above its case median except for 1 MiB text (42%).
Calls/s fell as much as 32% below its median. Taking medians limits the
effect of one unusually slow run. A 25% increase in time per call implies
a 20% drop in rate for uniform calls. The rate also catches sustained
slowdowns outside p50. MiB/s scales with rate at fixed size. Review tails
manually, especially when throughput falls. For 64-byte binary, p95 rose
over 150% above its median in one run. Both memory metrics varied by less
than 1% from their respective reference medians, leaving room for allocator
noise at 10%. Three runs cannot establish a statistical confidence bound.

## Reproduce and compare

Follow the [environment and trust requirements](../benchmarks/README.md#reproduce).
From the repository root, install the candidate and reference into separate
fresh environments using the same Python build. The example uses the
original benchmark revision. PyPI 0.0.1 lacks `run_bytes` and cannot run
the full harness. Use a reference with all three APIs and record both
full SHAs, host details and load. Wait for a quiet host with no concurrent
bootstrap or build. Set `WHEEL` to the absolute path of the reviewed
candidate wheel and verify its digest against the run summary. Use the
same interpreter and pinned build tools for the reference.

```sh
set -eu
work=$(mktemp -d)
mkdir "$work/source"
git archive 7b5ffa8c672517c6ebe1193bf31ad47db1958c72 > "$work/base.tar"
tar -xf "$work/base.tar" -C "$work/source"
python3 -m build --no-isolation --outdir "$work/dist" "$work/source"
sha256sum "$work/dist/"*.whl "${WHEEL:?Set WHEEL to the reviewed candidate wheel}"
python3 -m venv "$work/base"
python3 -m venv "$work/run"
"$work/base/bin/python" -m pip install --no-index --no-deps "$work/dist/"*.whl
"$work/run/bin/python" -m pip install --no-index --no-deps "$WHEEL"
for i in 1 2 3; do
    for wheel in base run; do
        uptime
        timeout 120s "$work/$wheel/bin/python" -I benchmarks/roundtrip.py > "$work/$wheel$i.md"
    done
done
python3 -I benchmarks/thresholds/check.py "$work"/run[123].md \
    --reference "$work"/base[123].md
```

Keep the same harness for both wheels. Six passes launch 7,632 echo
processes sequentially. Each pass has a 120 s timeout.
Each worker has a 60 s timeout and each call a
5 s timeout. Save only successful runs. The offline checker launches no
processes and reads six local regular files of at most 8 KiB each.
Supply three distinct paths per group in the original Markdown format.
Exit 0 means within budget, 1 lists alerts and 2 indicates unusable input.
The checker cannot verify provenance or host comparability. Keep it out of
automatic CI gates.

## Recorded comparison

The [raw tables](../benchmarks/thresholds/) repeat the source revision from the
[published run](../benchmarks/README.md#recorded-run) (`base1.md` through
`base3.md`) and test `d1f147375f307a00e01d564eb4c4ea13059c56a5`
(`run1.md` through `run3.md`). Both were installed as pyrattl 0.0.1.
The candidate ran first at 18:42:05–18:42:23 UTC on 2026-12-22, followed
by the reference at 18:42:42–18:43:03 UTC. Both used Anaconda CPython
3.13.5, GCC 11.2.0, coreutils 8.32, Amazon Linux 2023.9.20250929,
kernel 6.1.153-175.280.amzn2023.x86_64, AMD EPYC 7R13, 8 logical CPUs
and about 15 GiB RAM. Available memory ranged from 5.3 to 5.8 GiB,
swap usage was 4.9 GiB and one-minute load rose from 3.95 to 4.96.
These sequential groups on a shared host can confound timing with load.
For example, the original 1 MiB JSON p50 was 9.765 ms. Repeating that
wheel gave a median of 16.763 ms versus 13.113 ms for the candidate.
Avoid drawing speedup conclusions from this comparison.

Replay the comparison using the bundled reference and run the fixture tests.

```sh
python3 -I benchmarks/thresholds/check.py benchmarks/thresholds/run[123].md
# Expected exit 1 with 12 RSS alerts. Run tests separately.
python3 -I -m unittest discover -s benchmarks/thresholds -v
```

**Initial finding on `d1f1473`.** Worker RSS rose 10.83–19.76% across all cases.
No other metric crossed its limit. To isolate startup, run this command
three times with each environment's Python.

```sh
python -I -c 'import json, math, resource, statistics, subprocess, sys, time, tracemalloc, pyrattl; print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, len(sys.modules))'
```

Median RSS immediately after imports grew from 13,228 to 15,632 KiB
(94 to 121 loaded modules, including new imports of `pyrattl._capture`
and `pyrattl.project`). This reproduces a similar increase before any
request. Traced peak covers only one extra call and excludes those imports.
The [import investigation](import-cost.md) traced the extra dependencies
to the eager import of `Project`. The bridge now loads it on first access.

## Full comparison after deferring Project

On 2026-12-22 from 18:49:10 to 18:49:39 UTC, three alternating pairs
(reference first) ran on the same shared host with Anaconda CPython 3.13.5.
One-minute load fell from 3.70 to 3.16. Each full pass had an additional
120-second outer timeout. Both clean installs reported 0.0.1. The wheels
were built from source archives with the pinned release build tools.

| Source | Wheel SHA-256 |
| --- | --- |
| `7b5ffa8c672517c6ebe1193bf31ad47db1958c72` | `0cca1931d2dab985d9112ac2f412779298670a0301483fb9e55a2aa08af3e00a` |
| Package sources matching `aae37efff4615f4a8b32d9a5a64568cbe0e4ade3` | `a72892ebdfb7388dd1d7eccebab5952d89df5f2eb953bce0dc132a6977032385` |

The [six new tables](../benchmarks/thresholds/recheck/) produced **zero
alerts across 12 cases** against both the alternating and original references.
Against the alternating reference, median worker RSS ranged from −0.15%
to +3.47% (13,448–21,120 KiB for the changed wheel), traced peak from
−0.31% to +0.06%, p50 from −2.12% to +2.03% and calls/s from −1.55% to
+3.66%. The earlier RSS increase cleared for these bridge calls. Callers
that use `Project` still pay its import cost. Repeat on the final candidate.

```sh
tables=benchmarks/thresholds/recheck
python3 -I benchmarks/thresholds/check.py "$tables"/run[123].md --reference "$tables"/base[123].md
python3 -I benchmarks/thresholds/check.py "$tables"/run[123].md
```

## Proposed release review

1. For any alert, retain the tables and repeat with alternating wheels
   on a quiet, comparable machine. Check load, Python, coreutils, harness
   and payload equality. Treat incomplete runs as missing evidence.
2. If the change persists, isolate the affected sizes and APIs, profile
   startup or conversion costs and bisect revisions. Record the evidence,
   suspected cause, impact and owner in the release review.
3. Before release, verify a fix with the same comparison or document an
   explicit maintainer decision accepting the trade-off. Refresh reference
   tables only after review, with revision, environment and rationale.
   Keep the previous comparison available in history.

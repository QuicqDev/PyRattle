# Import cost for bridge callers

The [#34 investigation](https://github.com/QuicqDev/PyRattle/issues/34)
found higher peak RSS even before the first request. On the base wheel,
adding `-X importtime` to the probe below showed that importing
`pyrattl.project` pulled in `pathlib` and `dataclasses`, including
`inspect`, `ast` and `dis`. Bridge calls can leave that whole branch unloaded.

The package now imports the real class on first access to `pyrattl.Project`
and caches it. Static checkers see the direct import. `dir(pyrattl)` lists
the class without loading it. A star import or inspection that retrieves
each attribute will load it. Before first access, the class is absent from
`vars(pyrattl)`. Code using the submodule directly should explicitly
`import pyrattl.project`. Import errors in workspace dependencies surface
when the workspace API is loaded.

## Repeated startup probe

On 2026-12-22, using Anaconda CPython 3.13.5 on shared x86-64 Linux,
the median peak RSS for bridge imports fell by 2,578 KiB (16.2%).
Explicitly requesting the class restored the module count and approximately
the original footprint. Bounded capture stayed loaded in both cases.

| Installed wheel and imports | Median peak RSS (KiB) | Range (KiB) | Modules |
| --- | ---: | ---: | ---: |
| 7b5ffa8 | 13,346 | 13,284–13,424 | 96 |
| d1f1473 | 15,902 | 15,868–15,952 | 123 |
| This change on d1f1473 | 13,324 | 13,288–13,484 | 97 |
| This change plus Project | 15,920 | 15,884–15,980 | 123 |

Build each revision as a wheel and install each into a separate clean
virtual environment using the same interpreter. Run the following from
a shell with each environment's Python, adding `from pyrattl import Project;`
before `print` only for the last row.

```sh
python -I -c 'import json, math, resource, statistics, subprocess, sys, time, tracemalloc, pyrattl; print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, len(sys.modules))'
```

Warm each case once, then run 20 sequential rounds of fresh processes,
reversing the table order each round. Exclude warmups. Linux reports
the process high-water mark in KiB. Interpreter and environment setup
can change absolute values. This probe covers startup only. See the
[full round-trip comparison](performance.md#full-comparison-after-deferring-project)
for the follow-up measurements.

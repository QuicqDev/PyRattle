# PyRattle support matrix and API review

**The Python bridge supports CPython 3.10–3.15 on Ubuntu 24.04 x86-64.**
The maintainer approved this scope on 2026-12-23. You can use the bridge
without installing Rattle. See the [compatibility policy](compatibility.md)
for release lifetimes.

**Native Rattle support is pending.** The pinned compiler must build and
the native fixtures must pass on a compatible host before we can confirm
support for that toolchain. The source inspection and native targets below
do not extend the supported Python or platform range.

## Which combinations have evidence?

| Scope | Python | Platform | Rattle revision | Evidence |
| --- | --- | --- | --- | --- |
| Python bridge and offline tests of project wrappers | CPython 3.10, 3.11, 3.12, 3.13, 3.14, 3.15 | Ubuntu 24.04 x86-64 | None required | [All six CI jobs passed][run] using Python children, source fixtures and [simulated tool output](project-regressions.md). |
| Source inspection only | CPython 3.10.20, 3.11.15, 3.12.13, 3.13.5 | Amazon Linux 2023 x86-64 | [Pinned source][pin] | Local wheel check on [kept_contracts][sample] returned five clauses on each interpreter. |
| Native text, JSON and binary I/O | Python 3.10+ | Linux x86-64-v3 | [Pinned source][pin] | Target for [trusted cat](trusted-integration.md) and [zlib](zlib.md) runs. Live acceptance pending. |
| Compiler, Bazel projects and proof evidence | Python 3.10+ | Linux x86-64-v3 | [Pinned source][pin], Bazel [9.3.1][bazel] | Source review and offline tests. Live bootstrap and end-to-end validation pending. |
| Other interpreters, newer Python, other platforms or upstream revisions | Python 3.10+ | Includes macOS, Windows, WSL and ARM hosts | Any | Outside this CI matrix. No native compatibility claim. |

[Package metadata](../pyproject.toml) excludes Python below 3.10. The
[CI workflow](../.github/workflows/ci.yml) tests a freshly built wheel.
Each of the [six jobs][run] installed the wheel in a clean environment
and passed 260 tests with no skips. All six checked out the temporary
merge commit `0bd59c37fc13567d43c1bc35840b809c49cae21e` for PR #114.
Its Git tree matches [cdba3cb][base] on main. These results cover the
checkout wheel only. They do not validate a PyPI artifact or live compiler.

To reproduce the source check, call [inspect_contracts](contracts.md) on
the linked file with the checkout wheel installed. Expect status `present`,
two `requires` clauses on lines 11 and 18 and three `ensures` clauses on
lines 27, 31 and 38. This check reads source without compiling it.

The single upstream reference is [anthropics/rattle at
`3237c1496bb7566637d2bacf51c67d8c984d4e56`][pin]. Its [build guide][guide]
requires x86-64 Linux with AVX2. The [machine model][machine] assumes
x86-64-v3 and Linux 6.18 semantics. An architecture string or AVX2 alone
cannot establish those assumptions. [Tool discovery](toolchain.md) checks
OS and architecture but cannot determine CPU features or the Rattle revision.
Keep the revision and binary digest from the trusted build.

## Choosing a public API

[PyPI 0.0.1](installation.md) provides `from pyrattl import run, run_json`.
Install the unpublished 0.1.0 build for the additional APIs and options
below. Check the installed package with
`python -I scripts/check_install.py --checkout` from the repository root.

| Import from | Public entry points | What to rely on |
| --- | --- | --- |
| `pyrattl` | `run`, `run_bytes`, `run_json` | [Text or bytes](execution.md) return a completed process. [JSON](json.md) returns one decoded document of unknown shape. Validate it before use. |
| `pyrattl` | `Program`, `OutputLimitExceeded` | [Program](program.md) reuses settings across fresh children. Set both [capture limits](resources.md) to bound both streams. Overflow raises even with `check=False`. |
| `pyrattl.adapter` | `Adapter`, `byte_count_v1` | [Typed calls](adapter.md) validate a specific protocol. Generic JSON provides no such checks. |
| `pyrattl.toolchain` | `discover` | Inspect paths and optional version probes. Execution through the bridge never triggers discovery. |
| `pyrattl` or `pyrattl.project` | `Project` | [Invoke trusted tools](project.md) explicitly. Use `pyrattl.project.validate_target` for single local labels. |
| `pyrattl.build`, `pyrattl.testing`, `pyrattl.incremental` | `build`, `test`, `check_incremental` | Corresponding project methods report [artifacts](build.md), [test status](testing.md) and [development trials](incremental.md) separately. |
| `pyrattl.verify`, `pyrattl.proof` | `verify`, `proof_report` | [Project.check](verify.md) requests default checks. [Proof reports](proof.md) keep success without independent evidence indeterminate. Missing [assumptions](assumptions.md) remain unknown. |
| `pyrattl.compiler` | `compile_binary` | [Standalone compilation](compiler.md) skips proofs and requires `allow_unproved=True`. |
| `pyrattl.contracts`, `pyrattl.compiler_diagnostics`, `pyrattl.diagnostics` | `inspect_contracts`, `parse_diagnostics`, `explain_signal` | [Source clauses](contracts.md), [compiler messages](compiler_diagnostics.md) and [signal hints](diagnostics.md) aid inspection. None certifies a binary. |

For [asynchronous calls](async.md), import `run`, `run_bytes` and `run_json`
from `pyrattl.asyncio_bridge`. See the [API reference](api/README.md) for
result types, incremental comparisons and the [project CLI](cli.md).

Underscore-prefixed modules are implementation details. The [public API tests](../tests/test_public_api.py)
check the package exports and exercise them across a process boundary.

## Feedback behind the review

In a sample of 50 [open and closed issues][issues] reviewed on 2026-12-23,
the maintainer filed every issue and none had comments. The only public
discussion we found was the
[welcome post][welcome], with no replies. We found no direct PyRattle
user reports in either channel. [API review #32][review] still needs
direct feedback from human users.

In a separate AI first-use evaluation on 2026-12-23, Claude Opus ran the
text and JSON quickstart with stand-ins and flagged unclear CLI failures
and the need to pass `cwd` and `env` on each `Program` call. See the
[CLI diagnostics](cli.md) and [per-call settings](program.md). This
exercise provides neither human feedback nor native validation.

The following reports concern upstream Rattle.

- In [Rattle #257](https://github.com/anthropics/rattle/issues/257), a user
  reported SIGILL on a Debian x86-64 machine without AVX2 or BMI2 at this
  exact pin. Preserve the original return code and offer a separate signal
  hint. A positive exit of 132 alone cannot diagnose an unsupported CPU.
- In [Rattle #1662](https://github.com/anthropics/rattle/issues/1662), two
  modified programs passed proof checks and unsplit examples but miscounted
  across short reads. Keep proof reports separate from protocol tests.
  [Fragmentation checks](fragmentation.md) exercise selected read boundaries,
  including splits inside UTF-8 characters. Other schedules remain possible.

To report a gap, [open an issue](https://github.com/QuicqDev/PyRattle/issues)
with the installation source, Python version, OS and CPU, API call, expected
and actual results, and a minimal synthetic input. Include the upstream
revision and tool versions for native runs. Omit private arguments and logs.
For a new matrix entry, link the matching wheel test run and record native
results separately with the exact fixture and host details.

[run]: https://github.com/QuicqDev/PyRattle/actions/runs/51317190747
[base]: https://github.com/QuicqDev/PyRattle/commit/cdba3cb6859e2207dfb273cf4fe65988d8334030
[pin]: https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56
[bazel]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/.bazelversion
[guide]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md
[machine]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#the-machine
[review]: https://github.com/QuicqDev/PyRattle/issues/32
[sample]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/proving/proof-terms/tests/examples/resources/futures/kept_contracts/src/lib.rt
[issues]: https://github.com/QuicqDev/PyRattle/issues?q=is%3Aissue
[welcome]: https://github.com/QuicqDev/PyRattle/discussions/62

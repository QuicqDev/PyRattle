# Compatibility and migration

## Moving from PyPI 0.0.1 to 0.1.0

Keep existing `run` and `run_json` calls. Neither is deprecated. The
[published examples](https://pypi.org/project/pyrattl/0.0.1/) still use
caller-supplied executables. For a quick comparison on Linux, run this
block in each environment with a trusted `/bin/cat`.

```python
from pyrattl import run, run_json

result = run("/bin/cat", input="hello\n", timeout=5)
assert result.stdout == "hello\n"
assert run_json("/bin/cat", {"value": 42}) == {"value": 42}
```

As in PyPI 0.0.1, `run_json` raises `ValueError` before launching the child
if the [JSON input](json.md) contains NaN or positive or negative infinity.

Both functions retain the published [timeout behavior](execution.md).
If a computed deadline has passed, a negative finite timeout still raises
`subprocess.TimeoutExpired`. Booleans and `fractions.Fraction` remain
supported. Malformed and nonfinite timeouts are rejected before launch.

Follow the [installation checks](installation.md) to install the PyPI 0.1.0
release and the 0.0.1 migration baseline in separate environments.
Record the commit and wheel digest alongside the version.

When switching to `Program`, `run_bytes` or asynchronous calls, supply
nonnegative `int` or `float` timeouts. These APIs reject negative values
with `ValueError` and booleans or fractions with `TypeError`.

If you want to reuse a timeout and path, switch to [Program](program.md)
after the 0.1.0 checks pass. Use [run_bytes](execution.md) for binary
data that cannot be decoded as UTF-8.

```python
from pyrattl import Program, run_bytes

echo = Program("/bin/cat", timeout=5)
assert echo.run(input="hello\n").stdout == "hello\n"
assert echo.run_json({"value": 42}) == {"value": 42}
assert run_bytes("/bin/cat", input=b"\xff", timeout=5).stdout == b"\xff"
```

Each call still starts a fresh process. A relative path passed to
`Program` resolves at construction. Keep the standalone functions if
you need it resolved after each working directory change. To roll back,
restore the original imports and calls and switch back to the PyPI
environment. Importing either addition on 0.0.1 from PyPI fails.

## Call signatures and errors

For the [0.1.2 inventory](support.md), use the [API reference](api/README.md)
for exact signatures. For standalone calls, pass `executable, *args` to
`run` or `run_bytes` and `executable, payload, *args` to `run_json`.
The async functions use the same argument order. The `Program` methods
omit `executable` and append arguments to those saved at construction.

- All three accept keyword-only `timeout`, `stdout_limit`, `stderr_limit`,
  `cwd` and `env`. Each defaults to `None`. On a method, `None` inherits
  the configured timeout or capture limit. Supply `cwd` and `env` per call.
- Only text and bytes calls take `input=None` and `check=True`. They return
  `subprocess.CompletedProcess` with text or byte streams respectively.
  JSON always checks the exit status and returns `Any`. Validate the reply.
- [Bridge failures](errors.md) include launch errors (`OSError`), checked
  nonzero exits (`subprocess.CalledProcessError`), `subprocess.TimeoutExpired`,
  invalid UTF-8 (`UnicodeDecodeError`) and malformed JSON (`json.JSONDecodeError`).
  `OutputLimitExceeded` derives from `subprocess.SubprocessError` and applies
  even with `check=False`.
- [Project.invoke](project.md) returns a command record even on nonzero
  exit. Call `check_returncode()` to raise `subprocess.CalledProcessError`.
  [Direct compilation](compiler.md) can raise `pyrattl.compiler.CompileError`
  (a `RuntimeError`) with the completed command. Validation and launch
  errors can occur before a command record exists.

The [inline types](typing.md) support static checking. A `float` annotation
cannot express the timeout restrictions above. In pyrattl 0.1.0 through
0.1.3, calling `typing.get_type_hints` without extra namespaces raises
`NameError` on `Project.build`, `Project.test`, `Project.check` and
`Project.check_incremental`. On those versions, use `inspect.signature` to
display the signatures without resolving annotations. After 0.1.3,
`typing.get_type_hints` resolves these methods without extra namespaces.

## Release and support policy

The maintainer adopted this [compatibility policy](https://github.com/QuicqDev/PyRattle/issues/33)
on 2026-12-23. The [support matrix](support.md) covers the Python bridge
on CPython 3.10–3.15 on Ubuntu 24.04 x86-64. Native Rattle support remains
pending compiler and fixture validation.

Use PEP 440 versions `X.Y.Z` for final releases and `X.Y.ZrcN` for
candidates. Each new final needs a distinct version. These rules cover
documented public imports, call signatures, return values, exception
types, defaults and observable behavior such as [JSON framing](json.md).
Private helpers, exact diagnostic wording and features explicitly marked
experimental can change without the deprecation window.

| Release | Allowed changes |
| --- | --- |
| Patch (`Z`) | Compatible fixes, including restoring documented behavior |
| Minor (`Y`) | Compatible additions and deprecations. Before 1.0, also announced breaks after the window below |
| Major (`X`) | Breaking changes after the window, including the transition to 1.0 |

For example, adding an optional timeout preserves existing calls. Requiring
one, dropping a supported Python version or rejecting previously documented
JSON responses counts as a break. Version application protocols such as
[byte-count v1](protocol.md) separately. Keep the version field meaningful
by assigning incompatible frames a new protocol version.

Only the latest final minor line receives bug and security fixes, issued
as new patches. Support for that line ends when the next minor or major
final ships. Include the tested patch version in bug reports. Candidates
and source snapshots have no maintenance line and do not end support
for a final. PyRattle currently requires Python 3.10 or later. Check the
[CI matrix](../.github/workflows/ci.yml) for tested interpreters and hosts.
The [upstream revision](installation.md#build-rattle-from-source-if-needed)
identifies the reference toolchain. Check executable, CPU and OS
compatibility separately on every toolchain upgrade.

## Deprecation and removal process

1. Ship the replacement and announce the affected API or behavior in
   the [changelog](../CHANGELOG.md) and API guide. Include the first
   deprecated version, earliest removal version and date. For calls
   that can be detected at runtime, emit `DeprecationWarning` at the
   caller with the replacement. Test with `python -W default`.
2. Keep the old behavior for at least 90 days from that final release
   **and** through at least one subsequent minor final in the same
   major line. Prereleases and patches do not count. For example,
   deprecation in 0.2.0 requires compatibility throughout 0.3.x.
   Removal in 0.4.0 is possible only if the time requirement also holds.
   From 1.0 onward, removal additionally requires a new major version.
3. For each break, publish a migration guide alongside the candidate.
   Identify affected versions and callers, show runnable before and
   after examples, explain changed results and failures, and give
   verification and rollback steps. Link it from the changelog.
4. If delaying a security fix would leave users exposed, the fix may
   break compatibility in a patch without waiting. Follow the
   [private reporting process](../SECURITY.md) and document affected
   versions, mitigation and migration when disclosing the fix.

## Candidate checks

From the repository root, install the exact candidate wheel in a new
environment. Set `WHEEL` to its absolute path. Run on Linux with `/bin/cat`
and an executable temporary directory. Install the previous final in `.venv-release` first. For a candidate
following 0.1.2, use `.venv-release/bin/python -m pip install pyrattl==0.1.2`
after creating that environment.

```sh
python -m venv .venv-rc
.venv-rc/bin/python -m pip install --no-index --no-deps "${WHEEL:?Set WHEEL to the candidate wheel path}"
for py in .venv-release/bin/python .venv-rc/bin/python; do
    "$py" -I -m unittest discover -s tests -p test_migration.py -v || exit 1
    "$py" -I -m unittest discover -s tests -p test_public_api.py -k RunTests -k RunJsonTests -v || exit 1
done
.venv-rc/bin/python -I -m unittest discover -s tests -v
```

[Migration tests](../tests/test_migration.py) supply local stand-ins for
`./hello_rattle` and `./sort_numbers` and run the original Linux echo
example. They also check keyword calls using the original parameter names.
The selected [public API tests](../tests/test_public_api.py) exercise
text and JSON behavior, including failure modes. Require all three migration
and ten bridge tests to pass without skips on both wheels. Run both guide
blocks on the candidate and check the previous final's other examples
before promotion. Record artifact hashes, Python version, platform, results
and intentional breaks in the release checklist. Repeat on the exact
release artifacts and run [integration checks](integration.md) separately.

### Local compatibility check on 2026-12-23

On Amazon Linux 2023 x86-64 with CPython 3.13.5, the PyPI 0.0.1 wheel
and locally staged 0.1.0rc1 and 0.1.0 wheels passed all three published README
examples, the six original tests from the 0.0.1 source distribution and
the 13 shared checks above. Both guide blocks passed on both staged wheels.
The examples used Python stand-ins and Linux `/bin/cat`. This check covers
the bridge only. The staged wheels predate the starter changes. Repeat
these checks on the final artifacts before release approval.

| Wheel | SHA-256 |
| --- | --- |
| PyPI 0.0.1 | `c92b8cb7f7097c861a23ae0f19eb9ba5c9b2a39ae7a6b4cdfc8708111598b104` |
| Local 0.1.0rc1 | `a4561392930cfb47d16a73e1339ff59913ffe7a5da335e3a2931367857550661` |
| Local 0.1.0 | `d8c40d507d824e889dfd9814ac8efa8347b2c881c30503591d871c9d040ed2d0` |

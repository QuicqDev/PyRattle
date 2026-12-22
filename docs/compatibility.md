# Compatibility and migration

## Moving from PyPI 0.0.1 to this checkout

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

Follow the [installation checks](installation.md) to install the PyPI
wheel and checkout in separate virtual environments. At `d1f1473`, both
report `0.0.1`. Record the checkout commit and wheel digest alongside
the version. A version check alone cannot distinguish these builds.

If you want to reuse a timeout and path, switch to [Program](program.md)
after the checkout check passes. Use [run_bytes](execution.md) for binary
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

## Proposed release and support policy

**Pending maintainer confirmation.** The versioning rules, maintenance
lifetimes, deprecation windows and candidate checks below are proposals.
No support commitment or removal date has been approved here.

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

Under this proposal, only the latest final minor line would receive bug
and security fixes in its newest patch. Support ends when the next minor or major final
ships. Include the tested patch version in bug reports. Candidates
and source snapshots have no maintenance line and do not end support
for a final. PyRattle currently requires Python 3.10 or later. Check the
[CI matrix](../.github/workflows/ci.yml) for tested interpreters and hosts.
The [upstream revision](installation.md#build-rattle-from-source-if-needed)
identifies the reference toolchain. Check executable, CPU and OS
compatibility separately on every toolchain upgrade.

## Proposed deprecation and removal process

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

## Proposed candidate checks

From the repository root, install the exact candidate wheel in a new
environment. Set `WHEEL` to its absolute path. Run on Linux with `/bin/cat`
and an executable temporary directory.

```sh
python -m venv .venv-rc
.venv-rc/bin/python -m pip install --no-index --no-deps "${WHEEL:?Set WHEEL to the candidate wheel path}"
.venv-rc/bin/python -I -m unittest discover -s tests -p test_migration.py -v
.venv-rc/bin/python -I -m unittest discover -s tests -v
```

[Migration tests](../tests/test_migration.py) supply local stand-ins for
`./hello_rattle` and `./sort_numbers` and run the original Linux echo
example. Require both tests to pass without skips. Repeat the focused
command with the published environment, run both guide blocks on the
candidate and check the previous final's other examples before promotion.
Record the artifact hashes, Python version, platform, results and any
documented intentional breaks in the release checklist. A checkout
wheel run exercises the bridge only. Repeat against the actual candidate
and run [integration checks](integration.md) separately for real binaries.

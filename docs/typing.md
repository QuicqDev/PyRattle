# Using pyrattl with a type checker

The wheel includes inline annotations and the PEP 561 `pyrattl/py.typed`
marker. Install the wheel in the Python environment your checker uses.

`run` accepts text input and returns `subprocess.CompletedProcess[str]`.
Both `stdout` and `stderr` are strings. The return type of `run_json` is
`Any` because the executable determines the response shape. Validate the
decoded value before using it as a specific type.

## Check the installed wheel

From the repository root on Linux, use Python 3.10 or newer with `venv`
and pip. Install the development tools in a separate environment.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install build==1.6.1 hatchling==1.33.0 ty==1.5.0
./scripts/check-typing.sh
```

The script builds a fresh 0.1.1 wheel and installs it without dependencies into
a temporary environment outside the checkout. It verifies the installed
marker and runs ty on a copy of [the consumer](../typing_tests/consumer.py)
using that environment. The consumer is checked statically, so no Rattle
binary is required.

The wheel consumer also checks the return types of all four `Project`
operations. The bytes argument to `run` and the integer prefix passed to
`check_incremental` are intentionally invalid. The check fails if ty stops
reporting either argument error, because the corresponding ignore comment
would become unused.

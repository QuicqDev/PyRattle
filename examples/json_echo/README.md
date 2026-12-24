# Echo JSON in Rattle

This small project sends one JSON object to a Rattle executable and checks the
decoded response in Python. The Rattle program copies the JSON request to
stdout, so the example demonstrates the complete `run_json` round trip without
adding a JSON library to the Rattle target.

## Build the Rattle target

From the PyRattle repository root, use a trusted upstream Rattle checkout and
compiler as described in the [build guide](../../docs/build.md). Copy this
directory into that checkout's `rattle/` directory, then build it with Bazel.

```sh
mkdir -p "$module/examples/json_echo"
cp -R examples/json_echo/{BUILD.bazel,src} "$module/examples/json_echo/"
(cd "$module" && bazel build --announce_rc --run_validations //examples/json_echo:json_echo)
binary="$(cd "$module" && bazel info bazel-bin)/examples/json_echo/json_echo"
test -x "$binary"
```

Run the Python caller with the resulting executable. Install PyRattle in the
Python environment first with `python -m pip install .`.

```sh
python -I examples/json_echo/main.py "$binary"
```

Expected output

```json
{"message": "Hello from PyRattle", "values": [1, 2, 3]}
```

The caller sends UTF-8 JSON on standard input. `run_json` checks the child exit
status, decodes exactly one JSON response and returns the resulting Python
value. Only run a binary and build tools you trust because they execute with
your permissions.

## Licensing

The example source and build file are original and covered by PyRattle's MIT
license. Rattle remains under its own Apache-2.0 license in the upstream
checkout.

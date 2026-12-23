# PyRattle source API

Use the [starter](../../templates/starter/README.md) for a runnable project.
This reference describes the source checkout. Wheel metadata can keep the
same version across many commits. Installing `pyrattl` from PyPI may give
you a different API.

## Build and search offline

From a clean, trusted checkout in a fresh Python 3.10+ virtual environment,
build and install this revision, then run the [generator](generate.py).

```sh
python -m pip install .
python -I docs/api/generate.py "$(git rev-parse HEAD)" dist/api
```

Open the printed HTML path locally. Type a name, argument or phrase in
the search box, or use your browser's Find command without JavaScript.
Each heading links to that symbol within the same revision. For example,
append `#pyrattl.Program.run_json` to the file URL. The generated page
needs no server, network or other assets.

The generator inspects the installed wheel and uses the supplied full
Git commit as the directory name and page label. It cannot authenticate
the wheel's origin. Rebuild in a fresh environment for each checkout.
Use a dedicated output directory. Each run rewrites its `index.html`
with the current build first, followed by archived pages sorted by commit hash. Keep
the directory between builds to retain older revisions. Open
`dist/api/index.html` offline or serve the contents of `dist/api/` as a
static site. Relative links also work under a project subdirectory.
The command does not publish the site.

## Choose an API

| Task | Entry points and behavior |
| --- | --- |
| Run a trusted binary | [run, run_bytes](../execution.md) return a completed process. [run_json](../json.md) decodes one response. Validate its shape. |
| Run asynchronously | [asyncio_bridge](../async.md) supports cancellation, timeouts and capture limits. |
| Compare development trials | [IncrementalTrials](../incremental.md) compares repeated and fresh Rattle state for a selected prefix. |
| Reuse options | [Program](../program.md) starts a fresh process per call. [OutputLimitExceeded](../resources.md) identifies the stream and byte limit. |
| Adapt a JSON call | [Adapter, byte_count_v1](../adapter.md) check a specific request and response contract. |
| Use the CLI | [cli.main, cli.init](../cli.md) provide project commands and offline starter creation. |
| Configure a workspace | [Project, validate_target](../project.md) work with explicit paths and local labels. [discover](../toolchain.md) inspects tool availability. |
| Produce an executable | [Project.build](../build.md) reads Bazel events. [compile_binary](../compiler.md) uses prepared libraries and skips proofs. |
| Evaluate a target | [Project.test](../testing.md), [Project.check](../verify.md) and [Project.check_incremental](../incremental.md) record different evidence. Read the [proof report](../proof.md) before making any verification claim. |
| Inspect source and failures | [inspect_contracts](../contracts.md), [parse_diagnostics](../compiler_diagnostics.md) and [explain_signal](../diagnostics.md) help interpret source and process output. |

The HTML includes signatures, public methods and docstrings. When adding
a public module, update `MODULES` in the generator and this guide.

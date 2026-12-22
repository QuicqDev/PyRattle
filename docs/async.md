# Running programs with asyncio

Import the asynchronous functions from `pyrattl.asyncio_bridge`. Each call
starts a fresh local process. Use an event loop with subprocess support
(the default Proactor loop on Windows).

```python
import asyncio
import sys

from pyrattl.asyncio_bridge import run, run_json


async def main() -> None:
    result, reply = await asyncio.gather(
        run(sys.executable, "-c", "print(input())", input="hello\n", timeout=5),
        run_json(sys.executable, {"id": 42}, "-c", "print(input())", timeout=5),
    )
    print(result.stdout.strip(), reply["id"])


asyncio.run(main())
```

The example uses Python as a stand-in for a compiled executable. Pass your
trusted binary's path followed by individual arguments. Relative paths resolve
when the coroutine runs, before applying the child's `cwd`. There is no shell
or PATH lookup. An explicit `env` replaces the inherited environment.

- `run` takes UTF-8 text and normalizes output newlines. `run_bytes` preserves
  binary data. Both return a `subprocess.CompletedProcess` with separate stdout
  and stderr. Omitted input gives the child EOF. Nonzero exit raises
  `subprocess.CalledProcessError` unless you pass `check=False`.
- `run_json(executable, payload, *args)` writes one JSON line, rejects nonfinite
  request numbers, checks the exit status and parses one stdout document.
- `stdout_limit` and `stderr_limit` independently bound captured bytes before
  decoding. Exceeding either raises `pyrattl.OutputLimitExceeded`. Both default
  to unlimited. Set both when output size is uncertain.

## Cancellation and timeouts

Keep the task and await it after requesting cancellation so cleanup can finish.

```python
async def cancel_job(executable: str) -> None:
    job = asyncio.create_task(run(executable))
    await asyncio.sleep(0.1)
    job.cancel()
    try:
        await job
    except asyncio.CancelledError:
        print("Job cancelled")
```

On cancellation, timeout or output overflow, the bridge kills a running
direct child, waits for its exit and closes its pipes before propagating the
error. Cancellation during launch waits for launch to settle. The `timeout`
in seconds applies to communication and exit after launch. Cleanup may extend
the elapsed time. A timeout raises `subprocess.TimeoutExpired` with partial
output as bytes where available, including in text mode.

Descendants can survive and hold inherited pipes open. Use a timeout if that
is possible. The bridge provides no sandbox or process-tree supervision.

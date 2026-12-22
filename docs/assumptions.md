# Inspect a binary's assumptions

At Rattle revision `3237c1496bb7566637d2bacf51c67d8c984d4e56`, inspect
the successful target's default outputs. For `//pkg:app`, look for
`pkg/app.verdict.axioms` beside `pkg/app` under the configured bin directory.
Read the entire file, including continuations and any logic axioms. The
[conditional binary rule][conditional] publishes both files. The [ordinary
rule][ordinary] can publish a logic-only list or omit the list entirely.
A file left in the directory by another build is insufficient evidence.

The [foreign contract heading][format] describes a conditional guarantee
about the program's MIR. Each foreign contract is assumed. A false assumption
can invalidate even memory safety. The executable still depends on the
backend, linker, libc and all other native code in the image. Review the
[threat model][trust] before relying on any verdict.

## Internal collector for proof reports

`pyrattl._assumptions` is private. It does not run Bazel or establish proof
success. The [proof report](proof.md) calls it when independent metadata is available.

```python
from pyrattl._assumptions import collect

evidence = collect(expected_build, current_outputs)
print(evidence.source, evidence.status, evidence.scope)
if evidence.assumptions is not None:
    print(evidence.assumptions, end="")
```

Supply an independent `Build` with an explicit main-workspace label,
unique invocation ID and absolute configured bin root. For a proof report,
include the independently recorded input and configuration digests in
the output record’s `Build` as well. Supply `BinaryOutputs`
only from trusted metadata for that successful configured target in that
invocation. Include the published executable path and, if listed, the
sidecar path and its independently established SHA-256 hex digest. These
are Python inputs, not a claim that Bazel emits this record or digest.
Use stable local outputs in a trusted workspace during collection.

On a cache hit the same bytes may have an old timestamp. Require current
output membership and content identity again. Never derive the expected
digest by hashing a leftover sibling. Pass `None` if the adapter cannot
establish current outputs. Live discovery and independent cache validation remain open.

| Status | Meaning |
| --- | --- |
| `unbound` | No current output record or no identity for the listed sidecar. |
| `stale` | Target, invocation, configuration root, path or content mismatch. |
| `missing` | No sidecar listed, or the listed file is absent. |
| `unreadable` | Non-regular file, read error or invalid UTF-8. |
| `empty` | Matching zero-byte file. |
| `present` | Matching nonempty UTF-8 text, preserved verbatim. |

Only the last two return text and a digest. Only the pinned foreign heading
sets `conditional-mir`. Other scope is `unknown`. The collector does not
validate the completeness or truth of the text. No status establishes that
a program has no assumptions or that its executable is verified.

[conditional]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L284-L292
[ordinary]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L235-L252
[format]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/rattle/src/axioms.rt
[trust]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#with-foreign-code

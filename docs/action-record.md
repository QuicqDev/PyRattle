# Record an independently verified action

An action record is the reviewable boundary between a build observation and a
verification claim. It must describe one configured action and its published
outputs. A `BuildResult`, a zero exit code or a fresh assumptions file is not
an action record.

## Required record

Store these fields in a durable, authenticated record. Values are exact values
from the action and its trusted build service.

| Field | Required meaning |
| --- | --- |
| `workspace` | Canonical workspace identity and revision. |
| `invocation` | Unique Bazel invocation ID. |
| `target` | Explicit configured label, with no aspect substitution. |
| `configuration` | Bazel configuration ID and the independent configuration digest. |
| `inputs` | Digest of the complete checked source and dependency inputs. |
| `producer` | Toolchain, Rattle revision, rule version and cache producer. |
| `validation` | Proof command, result, complete event stream and validation scope. |
| `publication` | Exact default output paths, membership, lengths and output-group identity. |
| `sha256` | Independently measured digest for every published output. |
| `scope` | The guarantee and assumptions covered by the proof. |

The trusted-source mapping must identify who produced each field, how it was
authenticated and which invocation it covers. A source that only reads the
current output directory cannot establish `inputs`, `producer`, `validation`
or publication identity. A local file lookup can bind an assumptions sidecar
when its target, invocation, paths and digest match the record. It cannot turn
that sidecar into a proof verdict.

## Unavailable fields and review outcomes

Do not fill an unavailable field with a guessed value, a current timestamp or
a digest calculated from the file under review. Leave it unavailable and mark
the action `indeterminate`. Missing cache-producer identity, incomplete event
streams, conflicting target completions, substituted paths and untrusted
toolchain metadata all fail closed.

Review the following fixtures with the same checks used for production records.

| Fixture | Required result |
| --- | --- |
| `proved` | Accept only with a trusted proof attestation covering every required field and scope. |
| `unproved` | `skipped`, with explicit opt-in. It is never `verified`. |
| `cached` | Accept only when the cache producer and current configured target are bound to the record. |
| `substituted` | `indeterminate` or `stale` when any output, digest, target or invocation differs. |

## Forged-success review

Include a fixture whose fake Bazel tool prints `verified`, exits zero and leaves
plausible executable and sidecar files. The verifier must still return
`indeterminate` unless an independent attestation satisfies the record above.
Likewise, a `fresh` assumptions result is evidence about the assumptions file,
not evidence that Rattle accepted the program. Preserve the raw command output,
BEP bytes and diagnostics so a reviewer can reproduce the decision.

The current PyRattle adapter does not emit an independently supported
`verified` verdict for a normal local build. An action record documents what a
future trusted verifier must establish. It does not grant verification by
itself.

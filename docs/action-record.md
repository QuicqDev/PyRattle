# Action v1 evidence for a verification decision

The pinned build adapter alone cannot establish a positive verdict.
Action v1 describes the independently reviewed record for one configured
binary. An ordinary build lacks the trusted execution history that
[`proof_report` requires](proof.md#corroborate-a-positive-result).
The examples below assume no independent corroboration service.

## Trusted sources and unavailable fields

Compare a trusted build service's authenticated action history with the
independently expected build. The last column lists what a normal
[build](build.md) exposes through its command and Bazel Build Event Protocol
(BEP) stream, assuming a trusted workspace and Bazel. Mark missing values
**unavailable**. Never infer them from filenames, logs or the bytes under review.

| Action v1 field | Trusted source | Available today? |
| --- | --- | --- |
| `workspace` | Checkout service's repository, revision and local change manifest | Command working directory only. Source identity unavailable. |
| `invocation` | Launcher's unique ID matched to BEP build start UUID | Available for a matching start. |
| `target` | Requested label matched to one configured non-aspect completion | Label available. Rule kind unavailable. |
| `configuration` | Analysis record for flags, toolchain, proof mode and configuration digest | BEP configuration ID available. Full digest and mode unavailable. |
| `inputs` | Action input manifest including sources, dependencies, theorem files, options and any foreign image | Complete input digest and prechecked origins unavailable. |
| `producer` | Executor's action key, compiler and rule revisions, original worker or authenticated cache producer | Verdict producer and cache lineage unavailable. |
| `validation` | Executor's RattleVerdict result and results for every required check in the configured action graph | Target completion available. Individual proof and validation results unavailable. |
| `publication` | RattlePublish execution record linking its selected input to the published binary plus exact default output membership | Default files available on supported success. Producer-to-publication link unavailable. |
| `sha256` | Independent artifact manifest for verdict output, publication input, executable and each declared sidecar | BEP digests optional. Local hashes observable. Independent chain unavailable. |
| `scope` | Checker's statement of the property, assumptions and trust boundary | With independent binding, a foreign heading can indicate conditional MIR. Attested guarantee unavailable. |

For reviewed proof chains, `scope` must contain only `guarantee`, with
value `main-mir` or `conditional-mir`. Unsupported values or additional
fields block verification. Check the effective `report.scope` and
`report.diagnostics` before accepting a verified chain.

The following evidence supplies parts of the fields above. Each source must
authenticate the same action or a documented reuse of that action.

| Evidence | Trusted source | Available today? |
| --- | --- | --- |
| Verdict | Executor's successful [RattleVerdict][verdict] action result bound to the checked inputs and output | Unavailable from executable bytes. |
| Checks | Configured [check set][checks] and executor results for every `_validation` dependency | Unavailable from the default group. |
| Prechecked inputs | Release manifest for `build/checked` matched against each [RattleTake][take] input and copied result | Unavailable from target completion. |
| Cache producer | Cache service's authenticated original executor record, action key and reuse receipt | Unavailable from successful builds or timestamps. |

## Trace the pinned rules

1. Trace the [verdict inputs][verdict] to the [driver and output list](proof.md#what-the-pinned-build-publishes).
   Require successful completion for the exact checked program. The intermediate
   `NAME.verdict` contains executable bytes. A sidecar can precede completion.
2. Enumerate [transitive checks][checks] from configured dependencies and tests.
   Compare the [ordinary][ordinary] or [foreign][foreign] rule's `_validation`
   group with executor results. The default group cannot show that validations
   ran. Reject disabled or missing required checks. For [prechecked inputs][taken]
   under `--define checked=take`, require a trusted release manifest and matching
   digests for copied logic and library results. Record those trust assumptions.
3. Follow the exact verdict output into [RattlePublish][copy]. The same copy
   action can publish an unproved binary. Match action identities as well as
   hashes, even if two producers happen to emit identical bytes.
4. On a cache hit require the cache service's authenticated action key and
   original result, including validation and artifact identities. Bind the reuse
   to this workspace, configuration, target and invocation. An old timestamp
   alone neither confirms nor rules out reuse.

## Action fixtures and forged-success review

These synthetic cases use workspace `W`, target `//pkg:app`, inputs `I`
and requested scope `main`'s MIR contract under declared assumptions. Letters stand for
independent identities or digests. Each row is a separate invocation.

| Fixture | Action history | Decision |
| --- | --- | --- |
| `proved` | Run 1, config P. Verdict V succeeds with checks C. Publish copies V's output A to app with digest A. | Candidate only if every field and assumption is trusted. Current report stays `indeterminate`. |
| `unproved` | Run 2, config U. Link L produces B without V or validation C. Publish copies B to app. | Consistent success gives `skipped`. Offline `proof_report` also reports `skipped` with a diagnostic for observed unproved mode without opt-in. Reject. |
| `cached` | Run 3, config P. Cache returns A and C from run 1. | Require authenticated reuse of V and C in run 3. Without it reject replay. Current proved-mode report stays `indeterminate`. |
| `substituted` | Run 4, config P. V returns A but publication takes B from L. The sidecar still matches run 1. | Reject the broken link. A known executable digest mismatch yields `stale` freshness and an `indeterminate` verdict. |

Live `Project.check` and `verify` reject a known unproved mode before launch
without opt-in. An explicit unproved request always requires opt-in.

A fake Bazel tool prints `verified`, exits zero and reports a successful
configured target with plausible files. Even if both files match an independent
output index, that index cannot tell which action supplied the binary. Compare
runs 1 and 4 above. Check the publication input against V before relying on
the result. Without that link even `fresh` assumptions leave proof success
unknown. Stop the dependent gate, preserve sanitized failing inputs, command
output, BEP and diagnostics, then correct the evidence or narrow the claim
before retrying. Never claim native executable safety from a MIR contract.

[verdict]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/proofs.bzl#L287-L291
[checks]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/proofs.bzl#L250-L284
[ordinary]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L239-L252
[foreign]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L284-L292
[taken]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/checked.bzl#L4-L8
[copy]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L204-L214
[take]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/checked.bzl#L25-L53

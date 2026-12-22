# Inspect explicit Rattle source clauses

Use `inspect_contracts` on one UTF-8 `.rt` file. It runs no tools and reads no
imports, build outputs or artifact metadata.

```python
from pyrattl.contracts import inspect_contracts

report = inspect_contracts("src/lib.rt")
print(report.status, report.reason or "")
for clause in report.clauses:
    print(f"{report.source}:{clause.line}:{clause.column}", clause.function, clause.text)
```

The report records the supplied path as `source` and uses `provenance="source"`.
A path alone establishes no relationship to a selected build target, so
`target` is always `None`. Each clause has an unqualified function name, a
`kind` containing the first keyword, and exact `text` from that keyword through
the closing brace, including stars, labels and internal comments. Line and
column start at one, counting LF line breaks and Unicode code points. A tab
counts as one column. Repeated clauses remain in source order.

| Status | Meaning |
| --- | --- |
| `present` | The scan finished and found explicit clauses. |
| `empty` | The scan finished without finding any in the supported scope. This includes an empty file. |
| `partial` | A limit, unbalanced delimiter or unsupported form interrupted scanning. Only completed clauses are retained. |
| `unavailable` | The path is missing, nonregular or lacks the `.rt` suffix. |
| `failed` | Reading or decoding failed. |

Check `status` even when `clauses` is empty. For the last three statuses,
`reason` describes the problem. Files over 1 MiB are rejected before scanning.
The scanner stops at 4,096 clauses if another is encountered, and limits
individual delimiter and comment stacks to 256 levels.

## Scope at the upstream pin

The [signature parser](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/syntax/src/parser/signatures.rt)
and [clause lookahead](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/syntax/src/parser/types.rt)
recognize `requires`, `ensures`, `always`, `canceled`, `panics_only_if`, `spec`,
`total_if`, `ghost name: { … }` and `for "…" { … }` in function signatures.
For example, [kept_contracts](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/proving/proof-terms/tests/examples/resources/futures/kept_contracts/src/lib.rt)
has `requires { step-fn.pre step 1 }` on an async function and
`ensures { result < limit }` on a trait method. The trait's ghost field is
outside the signature. Within clause braces, Antt uses `--` line comments
and nested `{- … -}` comments.

This is best-effort lexical inspection. It skips function bodies, attributes
and macro invocation groups and does not expand macros, resolve names or
validate types or Antt terms. Unusual type syntax, generated declarations or
malformed input can produce missed or misidentified clauses even on a finished
scan. Source spelling establishes no compiled semantics, implicit contracts,
foreign assumptions or verification verdict. Validation here uses source
fixtures only. Live toolchain acceptance remains pending.

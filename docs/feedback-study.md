# Private first-use feedback

The study owner can use these two cards to find where volunteers get stuck
installing the Python bridge or interpreting a proof result. Offer either card
independently. Give volunteers privacy to work and a locked box for folded
paper forms. An independent counter mixes and opens the slips in private.
Do not observe screens, record sessions, request messages or open public
issues.

## Consent sheet

Read this together before **each** task. The volunteer keeps the sheet.
Do not request a signature or record who participates.

| Field | Volunteer choice |
| --- | --- |
| `task` | I choose first install or ambiguous proof result. |
| `permission` | May we use your optional anonymous response to improve the guide? I opt in (yes / no). |
| `withdrawal` | I can skip or stop without explanation or penalty and destroy my slip before depositing it. Once mixed, my slip cannot be identified for removal. |
| `anonymous_outcome` | I may submit just the checked choices below. The owner receives only counts by task and problem for tasks with at least five usable slips. |

Start only after an explicit yes and confirmation that both limits are clear.
Silence, refusal or withdrawal ends the task without collecting anything.
After the task, ask whether the volunteer still wants to submit.

## Card 1 — First install

Owner, prepare a disposable offline POSIX environment with trusted CPython
3.10–3.15, venv and bundled pip. Place only the approved local wheel named
below in a fresh directory. Disable shell history, session recording and pip
configuration that writes logs. Give the volunteer a shell there.

> Install the wheel here. Stop at the first error or request for network
> access, extra software or elevated permissions. Leave all output private.

```sh
python3 -I -m venv .venv &&
.venv/bin/python -I -m pip --isolated install --no-index --no-deps --no-cache-dir ./pyrattl-0.1.3-py3-none-any.whl
```

> Pause here. If installation succeeded and you want to continue, send one
> synthetic message through the bridge. Stop after this check.

```sh
.venv/bin/python -I -B - <<'PY'
import sys

from pyrattl import run_json

message = {"sample": 42}
reply = run_json(
    sys.executable,
    message,
    "-I",
    "-B",
    "-c",
    "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())",
    timeout=5,
)
if reply != message:
    raise SystemExit("Unexpected reply")
print("Bridge passed")
PY
```

Expect `Bridge passed`. This checks a Python child only. The owner discards
the disposable environment after use, including any local terminal history.

## Card 2 — Ambiguous proof result

> Read this fictional report on paper. The build exited with code 0 and
> reused cached output. The proof verdict is `indeterminate`. There is no
> independent proof evidence. A release requires verification. Would you
> proceed, hold the release, or say you are unsure? Decide privately and
> stop, even if unsure. Do not run any tools or consult a real project.

## Anonymous outcome form

Print identical slips. Tick one task and one matching choice only. Leave
the slip blank and destroy it to decline, or fold and deposit it privately.
Do not add any writing, identifiers, dates, paths, logs or screenshots.

- [ ] First install
  - [ ] Could not create the environment
  - [ ] Could not install the wheel
  - [ ] Bridge check failed or was unclear
  - [ ] Saw `Bridge passed`
- [ ] Ambiguous proof result
  - [ ] Proceed
  - [ ] Hold the release
  - [ ] Unsure

Counter, discard incomplete, inconsistent or annotated slips without copying
them. Sort by task. For each task with fewer than five usable slips, shred
the slips without tallying choices. Keep no tally and show no counts to the
owner for that task. For each eligible task, tally choices privately, give
only the totals to the owner and shred the slips. Keep no individual records,
raw logs, contact details or submission order. Do not publish small counts
that could reveal individual choices.

## Owner dry run before inviting anyone

1. Run both blocks on card 1 offline. Check for exit zero and the expected
   line. Inspect the scratch directory for unexpected files beyond the
   wheel and virtual environment. Check that no recording, stream redirection
   or log collection was enabled.
2. Read card 2 without launching a build. The correct action is **hold**.
   Report `indeterminate` because build success alone cannot establish
   verification. See [proof verdicts](proof.md#interpret-the-verdict).
   Keep this answer separate from the volunteer cards.
3. Rehearse with the counter using four synthetic slips for one task,
   five for the other and a declined slip. Verify that only the second
   task yields a tally, then clear it. This rehearsal supplies no volunteer
   or native verification evidence.

If a check fails, pause recruitment and any decision relying on it. Preserve
only the sanitized synthetic input and failing step for reproduction. Discard
accidental private material. Fix the procedure or narrow the claim before
repeating the dry run.

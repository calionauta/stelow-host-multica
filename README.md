# stelow-host-multica

Install **[stelow](https://github.com/calionauta/stelow)**'s skills onto a
[Multica](https://multica.ai) workspace: the skills imported, the agents that use
them created, and each agent carrying exactly the skills the config names — from
the CLI, idempotently, with no clicks in the UI.

This is an **installer**, not a workflow engine. It ships no runtime, no UI and no
daemon, and it does not decide how your board is laid out. Everything it does is
`multica` CLI calls you could type yourself; it exists so you do not have to, and
so the mapping stays reviewable.

```
config/host.json       the stelow pin (a commit) + multica defaults (runtime, model, prefix)
config/install.json    which agent carries which skills, and its instructions file
agents/_adapter.md     how to use a stelow skill, prepended to every agent
agents/*.md            agent identity, one file per agent
bin/stelow-host        plan | apply | verify | status
tests/run.py           the plan, idempotency, refusal and CLI-shape suite
```

## What it does not do

It used to also build boards: three workflows, stage columns, gates and the
hand-offs between them. That was a copy of a state machine that
`calionauta/stelow` has since deleted (stelow#142), and every rule in it had to be
re-read from upstream on each change. A board is your team's; a skill is what
stelow actually guarantees. So this repo now installs skills and leaves the board
to whoever owns it — including the columns, the status keys and the gates.

## Install

```bash
cp config/host.json config/host.local.json   # gitignored: your workspace ids
$EDITOR config/host.local.json               # runtime_id is required to create an agent
MULTICA_BIN=multica ./bin/stelow-host plan   # what would change; no writes, works offline
./bin/stelow-host apply                      # converge
./bin/stelow-host verify                     # exit 1 when the workspace drifts
```

`plan` prints the same three answers `apply` acts on: which skills are missing,
which agents are created, which are updated (including an extra skill to drop). It
also runs with no CLI at all — then it shows what `config/install.json` asks for
and says the live comparison was skipped, which is what you want in a review.

`apply --refresh` re-imports the skills this config names instead of leaving
existing ones alone. Do not refresh blindly: the pin is a commit, so a refresh of
the same pin is a no-op, and a refresh after moving the pin is a methodology
change that should be a deliberate act.

### Exit codes

| code | meaning |
|---|---|
| 0 | plan rendered, apply converged, verify clean |
| 1 | `verify`/`status` found drift (missing skill, agent to create/update, extra skill) |
| 2 | unusable config or the CLI refused a call; the message names what to fix |

## The pin

`config/host.json` names `calionauta/stelow` at a **commit**, never a branch. A
branch re-imports different bytes on every run and nothing shows it. Moving the
pin is a reviewable one-line change, and `verify` is what tells you a workspace
still matches it.

## Tests

```bash
python3 tests/run.py
```

The suite drives a fake workspace, so it proves the plan is right and that the
writes are the ones the plan promised — not that a real workspace accepts them.
The one thing a fake would hide is the arguments themselves, so those have their
own witness: a renamed flag fails a test instead of the first real `apply`.

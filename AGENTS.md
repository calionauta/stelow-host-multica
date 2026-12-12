# stelow-host-multica

Install **stelow**'s skills onto a [Multica](https://multica.ai) workspace with the
`multica` CLI.

**What this is:** an installer. No runtime, no daemon, no UI, no opinion about your
board. Every write is a `multica` CLI call; `bin/stelow-host plan` prints them
before anything happens.

## Install it on a workspace (read this first)

Prerequisites: `python3` (stdlib only), an authenticated `multica` binary on
`PATH` or `MULTICA_BIN`, and a runtime id (`multica runtime list`, or
`multica.runtime_id` in `config/host.json` — env wins). The runtime must be online
and the account must own the workspace.

```bash
cp config/host.json config/host.local.json   # gitignored: your ids
python3 bin/stelow-host plan                 # what would change; no writes
python3 bin/stelow-host apply                # converge skills + agents
python3 bin/stelow-host verify               # exit 1 on drift
python3 bin/stelow-host status               # one-screen summary
```

Success looks like `verify` printing `ok: workspace matches config`, and `plan`
showing `skills to import: 0`.

Failure modes worth knowing: a `skill import` that does not register means the
skill name or the pin is wrong, and the tool names the URL it tried. A missing
`runtime_id` refuses agent creation instead of creating an agent nothing can run.
An ambiguous `skill list` payload refuses to guess, because guessing `[]` would
duplicate every skill on the next run.

## What lives where

| path | what it is |
|---|---|
| `config/host.json` | the pin (a commit), multica defaults, agent naming |
| `config/install.json` | which agent carries which skills, and its instructions file |
| `agents/_adapter.md` | how to use a stelow skill; prepended to every agent |
| `agents/*.md` | agent identity, one file per agent |
| `bin/stelow-host` | `plan`, `apply`, `verify`, `status` |
| `tests/run.py` | the suite; a fake workspace, plus a witness for the CLI arguments |

## Rules

- **The pin is a commit.** A branch re-imports different bytes on every run and
  nobody sees it. Moving the pin is a one-line, reviewable change.
- **A skill already present is left alone.** `apply --refresh` is the deliberate
  act of re-importing; without it, applying twice writes nothing.
- **The config is authoritative.** An agent carrying a skill the config no longer
  names gets it dropped, and `verify` says so before `apply` does it.
- **No hidden state.** The tool writes nothing outside the workspace and the tests
  use a temp dir; there is no cache, no lock file, and nothing to sync.
- **Refusals name the fix.** Exit 2 is a call that failed or a config that cannot
  be honoured, always with the path or the URL in the message.

## Tests

```bash
python3 tests/run.py     # 22 tests, no network, no CLI
```

The suite drives a fake workspace: it proves the plan is right and that the writes
are the ones the plan promised. It cannot prove a real workspace accepts them, so
the CLI arguments have their own test — a renamed flag fails there instead of on
the first real `apply` (that is how the update path was caught passing a name
where the CLI takes an id).

# agent-team

A small, project-agnostic agent team layer on top of [herdr](https://). Boot a
standing roster of Claude agents (Product Manager, Tech Lead, Code Reviewer) for
whatever git repo you are standing in, and let the Tech Lead spawn developer
workers on isolated worktrees.

## Layout

A Python package (`agentteam/`) installed as console scripts:

- `team-up` — boot the standing roster for the current repo (idempotent).
- `team-task` — hand a task to a developer, **reusing an idle worker** when one is free (the command the TL reaches for).
- `team-worker` — spawn one developer on its own git worktree (the explicit always-new path).
- `team-dev-qe` — boot (idle) one developer worker + an adversarial QE (the day-to-day workhorse).
- `team-pm-dev-qe` — boot (idle) a PM + one developer worker + QE (feature work needing product direction).
- `team-pool` — show free vs busy developer workers per model tier for the current repo.
- `team-watch` — backstop that wakes the Tech Lead when a worker goes quiet (started automatically by the two above).

Modules: `naming` (pure derivation), `herdr` (the single JSON choke point over the herdr CLI), `gitutil`, `startup` (the spawn/retry/await-ready state machine), `pool` (tier-aware selection), `roster` (orchestration), `cli` (entry points). `roles/` holds the project-agnostic role prompt templates filled in at boot. `bin/team-guard` is a bash PreToolUse hook (kept in bash deliberately). `tests/` is a `pytest` suite.

## How it names things

Agents are labeled with a two-letter prefix taken from the project folder name
(`hyperhat` → `HY`, `cos-orchestrator` → `CO`): `HY_PM`, `HY_TL`, `HY_REVIEW`,
and workers `HY-<Model>-<ID>`. This keeps teams in different projects from
colliding on the same herdr labels.

## Communication topology

- The **PM** talks only to the **TL** and you.
- The **TL** talks to you, the **developers**, and the **PM**.
- Developers report back to the TL.

## Install

```sh
./install              # venv + pip install -e . + symlink the commands into ~/.local/bin (idempotent)
./uninstall            # removes those symlinks
```

Override the target dir with `BIN_DIR=/some/dir ./bin/install`. The scripts
resolve their own location (following symlinks), so the project is relocatable:
move it anywhere and the symlinks keep working.

## Use

```sh
cd ~/projects/your-repo
team-up                                 # boots PM, TL, REVIEW for this repo
# the TL then delegates:
team-task sonnet "implement X" ENG-123  # reuses an idle worker, else spawns one
```

### Reuse-first delegation

`team-task` is the default path. It looks for an idle, interactive-ready worker
of the requested model tier whose worktree belongs to this repo:

- **A worker is free** → it resets that worktree to a clean slate on the latest
  base branch, starts a fresh task branch, and delivers the task to the existing
  agent. No new worktree is created, so idle worktrees stop piling up.
- **None is free** → it spawns a new worker (same as `team-worker`).

Pass `--new` to force a brand-new worker (for extra parallelism), or call
`team-worker` directly for the always-new path. Both commands pre-accept Claude's
startup prompts, wait until the agent is interactive before delivering the task,
and start `team-watch` in the background so the TL is pinged when the worker
finishes — no manual backstop step.

Because a reused session carries its prior-task context, keep each task
self-contained; the worker is instructed to confirm a clean worktree on the
latest base before starting.

### Adversarial QE

A **Quality Engineer** verifies behaviour from *outside* the code — its job is
to find failures, not confirm success. It works from the **issue as the
contract**, never the source, and its instructions deliberately prescribe no
verification method — it figures out its own, which is what catches failures the
dev didn't anticipate. It reports `[PASS]/[FAIL]/[WARN]` with evidence per
expectation; blockers gate the merge.

Verification is governed by the **QE Handoff Contract**, a two-sided agreement.
The dev's side must be met first: code implemented + unit-tested, **system
deployed at a known location**, the issue stating usage / golden path / correct
output, and a black-box tool if standard tooling (bash/curl + DB) can't exercise
the feature. QE **hard-gates** if the system isn't deployed or the issue has no
verifiable expectations. QE boots rooted in `<project>/qa/` — an empty directory
(no source) with a symlinked `.env`. QE rides along in three modes:

```sh
team-up                # full standing team, now incl. QE
team-dev-qe            # one dev worker + QE — the day-to-day workhorse
team-pm-dev-qe         # PM + one dev worker + QE
```

All three just boot the agents idle — you drive them; the tier (optional,
default Sonnet) only picks the dev's model.

Requires `herdr` (running), `git`, `python3`, and the `gh` CLI (for the reviewer).

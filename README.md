# agent-team

A small, project-agnostic agent team layer on top of [herdr](https://). Boot a
standing roster of Claude agents (Product Manager, Tech Lead, Code Reviewer) for
whatever git repo you are standing in, and let the Tech Lead spawn developer
workers on isolated worktrees.

## Layout

- `bin/team-up` — boot the standing roster for the current repo (idempotent).
- `bin/team-worker` — spawn one developer on its own git worktree.
- `bin/team-watch` — backstop that wakes the Tech Lead when a worker goes quiet.
- `lib/common.sh` — shared helpers (repo + prefix + base-branch detection, role rendering).
- `roles/` — shared, project-agnostic role prompt templates filled in at boot.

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

Put `bin/` on your `PATH`, or symlink the commands into a dir already on it:

```sh
ln -sf "$PWD/bin/team-up"     ~/.local/bin/team-up
ln -sf "$PWD/bin/team-worker" ~/.local/bin/team-worker
ln -sf "$PWD/bin/team-watch"  ~/.local/bin/team-watch
```

The scripts resolve their own location (following symlinks), so the project is
relocatable: move it anywhere and the symlinks keep working.

## Use

```sh
cd ~/projects/your-repo
team-up                                   # boots PM, TL, REVIEW for this repo
# the TL then runs:
team-worker sonnet "implement X" ENG-123  # spawns a developer on a worktree
```

Requires `herdr` (running), `git`, `jq`, and the `gh` CLI (for the reviewer).

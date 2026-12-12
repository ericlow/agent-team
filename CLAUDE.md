# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A small, project-agnostic layer on top of **herdr** (a terminal multiplexer for coding agents). It boots a standing roster of Claude agents — Product Manager, Tech Lead, Code Reviewer — for whatever git repo you are standing in, and lets the Tech Lead spawn developer workers on isolated git worktrees. The whole thing is pure bash; there is no build step and no test suite.

## Commands

```sh
team-up                                    # boot PM + TL + REVIEW for the current repo (idempotent)
team-worker <opus|sonnet|haiku> "<task>" [TICKET-NNN]   # spawn a developer on its own worktree
team-watch <agent-name> [timeout-ms]       # block until a worker reaches done/blocked/idle (TL backstop)
```

- `team-up` and `team-worker` **operate on `$PWD`'s git repo**, not on this repo — they are meant to be run from inside a target project.
- Syntax-check a script after editing: `bash -n bin/team-up`. If `shellcheck` is installed, lint with `shellcheck bin/* lib/common.sh`.
- Requires `herdr` (server running), `git`, `jq`, and `gh` (for the reviewer). `team-up`/`team-worker` abort if the herdr server isn't running.

## Install

The scripts resolve their own location through symlinks, so symlink `bin/` onto `PATH` and the project stays relocatable:

```sh
ln -sf "$PWD/bin/team-up"     ~/.local/bin/team-up
ln -sf "$PWD/bin/team-worker" ~/.local/bin/team-worker
ln -sf "$PWD/bin/team-watch"  ~/.local/bin/team-watch
```

## Architecture

**Three layers: scripts (`bin/`) → shared helpers (`lib/common.sh`) → role templates (`roles/`).**

- `lib/common.sh` is the sourced core. Every script re-resolves its own real path through symlinks, then sources this file via `../lib`. It provides:
  - `hh_repo` — git root of `$PWD` (or `$PWD` if not a repo).
  - `hh_prefix REPO` — the **two-letter uppercase label prefix** from the folder name (`hyperhat` → `HY`, `cos-orchestrator` → `CO`). This is the keystone: it namespaces every agent so teams in different projects don't collide on herdr labels.
  - `hh_base_branch REPO` — default branch (`origin/HEAD`, else `main`/`master`, else current).
  - `hh_render_role ROLE REPO PREFIX` — the templating step. Role files in `roles/` contain `{{REPO}}`, `{{PREFIX}}`, `{{PREFIX_LC}}`, `{{PM}}`, `{{TL}}` placeholders; this `sed`-fills them with the concrete repo path and teammate agent names and writes the result to `.rendered/` (gitignored). That rendered file is passed to Claude via `--append-system-prompt-file`.

- **Naming scheme** (consistent across scripts): standing agents are `<PREFIX>_PM` / `<PREFIX>_TL` / `<PREFIX>_REVIEW` (herdr workspace *labels*, uppercase with underscore); their herdr *agent names* are the lowercased hyphenated form (`hy-pm`, `hy-tl`). Workers are labeled `<PREFIX>-<Model>-<ID>` (e.g. `HY-Sonnet-2`) with agent name `<prefix>-<tier>-<id>`. `team-worker` computes the next `<ID>` by scanning existing herdr workspace labels.

- **Isolation model.** `team-up` creates one herdr workspace per standing role in the repo checkout. `team-worker` creates a **git worktree + herdr workspace** per developer (`herdr worktree create --base <base> --branch <branch>`), so workers never collide and never touch the base branch. Workers run `--dangerously-skip-permissions` *because* they are confined to a throwaway worktree branch that only the TL merges.

- **Communication topology is enforced by the role prompts, not code:** PM talks only to TL and Eric; TL talks to Eric, PM, and developers; developers report up to the TL; the reviewer posts reviews in its own pane for Eric. Workers always push a `DONE`/`BLOCKED`/`NEEDS-REVIEW` message to the TL as their final action; `team-watch` is the mechanical backstop the TL runs **as a background task** so it gets re-invoked even if a worker goes silent.

- **Model tiers** map to difficulty: `opus` = hard/architectural/risky, `sonnet` = standard features, `haiku` = mechanical. The TL chooses per task.

## team-guard (role permission hook)

`bin/team-guard` is a Claude Code **PreToolUse hook** that hard-blocks tools a role may not use: PM and reviewer cannot Edit/Write; reviewer additionally cannot `git push`/`merge` or `gh pr merge`/`--approve`. It identifies the role by reading `~/.local/state/agent-team/roles/<HERDR_WORKSPACE_ID>`; an absent file means "not a team agent" and everything is allowed.

Note: as of now `team-guard` is untracked and **nothing writes that role-state file yet** — its header says `team-up`/`team-worker` should stamp it at start, but they don't. Wiring that stamping (and registering the hook in the target repo's settings) is the missing piece if you're working on the guard.

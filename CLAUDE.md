# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A small, project-agnostic layer on top of **herdr** (a terminal multiplexer for coding agents). It boots a standing roster of Claude agents — Product Manager, Tech Lead, Code Reviewer — for whatever git repo you are standing in, and lets the Tech Lead spawn developer workers on isolated git worktrees. The whole thing is pure bash; there is no build step and no test suite.

## Changelog

**Discuss before you record.** Before writing a changelog entry, have a discussion with the user about *why* the change is being made and agree on the reasoning. The changelog captures the conclusion of that discussion — not a guess made while editing.

Record it in `CHANGELOG.md` in the same change, newest first, grouped under a `## YYYY-MM-DD` heading. Each entry is:

- a **what** line — terse, user-facing, what changed (≤120 characters), then
- **up to 3 indented `- why:` bullets**, each ≤120 characters.

**Only strong whys.** A why earns its place only if it is one of: hard evidence (measured numbers/results), a concrete failure it prevents, or a non-obvious design/causal rationale you couldn't reconstruct from the code. A line that merely restates the what, asserts a generic benefit ("clearer", "the common case"), or states a platitude is **weak — omit it.** One strong why beats three padded ones; zero is better than a weak one. Use the extra bullets only when a change **shifts how we work in agent teams** (delegation, parallelism, reuse, cost/token lessons) and each carries its own evidence or rule.

This is the running history of the system; keep it current with every change to the scripts, roles, or docs.

## Commands

```sh
team-up                                    # boot PM + TL + REVIEW + QE for the current repo (idempotent)
team-task [opus|sonnet|haiku] "<task>" [TICKET-NNN] [--new]  # reuse-first (tier optional, defaults sonnet); else spawn
team-worker [opus|sonnet|haiku] "<task>" [TICKET-NNN]        # explicit always-new (tier optional, defaults sonnet)
team-dev-qe [opus|sonnet|haiku]            # boot (idle) one dev worker + adversarial QE — tier picks the dev's model
team-pm-dev-qe [opus|sonnet|haiku]         # boot (idle) PM + one dev worker + QE — tier picks the dev's model
team-pool                                  # show free vs busy workers per model tier for the current repo
team-watch <agent-name> [timeout-ms] [--notify <tl>]         # block until a worker settles (auto-started by the two above)
```

- `team-up`, `team-task` and `team-worker` **operate on `$PWD`'s git repo**, not on this repo — they are meant to be run from inside a target project.
- `team-task` is the default the TL uses; `team-worker` (or `team-task --new`) forces a fresh worker.
- Syntax-check a script after editing: `bash -n bin/team-up`. If `shellcheck` is installed, lint with `shellcheck bin/* lib/common.sh`.
- Requires `herdr` (server running), `git`, `jq`, and `gh` (for the reviewer). `team-up`/`team-worker` abort if the herdr server isn't running.

## Install

Run `./install` (at the repo root): it symlinks the three commands into `~/.local/bin` (override `BIN_DIR`), idempotently; `./uninstall` removes them (only links pointing back at this repo). The scripts resolve their own location through symlinks, so the project stays relocatable.

## Architecture

**Three layers: scripts (`bin/`) → shared helpers (`lib/common.sh`) → role templates (`roles/`).**

- `lib/common.sh` is the sourced core. Every script re-resolves its own real path through symlinks, then sources this file via `../lib`. It provides:
  - `hh_repo` — git root of `$PWD` (or `$PWD` if not a repo).
  - `hh_prefix REPO` — the **two-letter uppercase label prefix** from the folder name (`hyperhat` → `HY`, `cos-orchestrator` → `CO`). This is the keystone: it namespaces every agent so teams in different projects don't collide on herdr labels.
  - `hh_base_branch REPO` — default branch (`origin/HEAD`, else `main`/`master`, else current).
  - `hh_render_role ROLE REPO PREFIX` — the templating step. Role files in `roles/` contain `{{REPO}}`, `{{PREFIX}}`, `{{PREFIX_LC}}`, `{{PM}}`, `{{TL}}` placeholders; this `sed`-fills them with the concrete repo path and teammate agent names and writes the result to `.rendered/` (gitignored). That rendered file is passed to Claude via `--append-system-prompt-file`.

- **Naming scheme** (consistent across scripts, centralised in `lib/common.sh`): standing agents are `<PREFIX>_PM` / `<PREFIX>_TL` / `<PREFIX>_REVIEW` (herdr workspace *labels*, uppercase with underscore); their herdr *agent names* are the lowercased hyphenated form (`hy-pm`, `hy-tl`). Workers are labeled `<PREFIX>_dev-<Model>-<ID>` (e.g. `HY_dev-Sonnet-2`) — the lowercase `_dev-` segment sorts them *after* the uppercase standing roster in the herdr sidebar instead of adjacent to `<PREFIX>_PM` — with agent name `<prefix>-<tier>-<id>`. The label format lives in `hh_worker_label`/`hh_worker_label_prefix`; `hh_next_worker_id` computes the next `<ID>` by scanning existing herdr workspace labels.

- **Worker pool / reuse.** The preferred path is `team-task`, which calls `hh_find_idle_worker` to locate an idle (`agent_status: idle` + `interactive_ready`) worker of the same tier whose worktree belongs to this repo (cross-referencing `herdr worktree list --cwd <repo>` so repos sharing a 2-letter prefix never hand each other's workers out). On a hit it `hh_clean_worktree`s the worktree (fetch → `reset --hard <base>` → `clean -fd` → fresh branch) and delivers the task to the *existing* agent; on a miss it `exec`s `team-worker`. So finished workers are recycled instead of a new worktree accruing per task. Reuse is **tier-aware** — a Sonnet worker can't serve an Opus task, so only a same-tier free worker is reused. Reused Claude sessions keep prior context, so `team-task` prepends a "confirm clean worktree, ignore prior context" preamble and the developer role reinforces it. `team-pool` (and a summary line `team-task` prints) shows free-vs-busy workers per tier via `hh_pool_lines`/`hh_pool_summary`.

- **Isolation model.** `team-up` creates one herdr workspace per standing role in the repo checkout. `team-worker` creates a **git worktree + herdr workspace** per developer (`herdr worktree create --base <base> --branch <branch>`), so workers never collide and never touch the base branch. Workers run `--dangerously-skip-permissions` *because* they are confined to a throwaway worktree branch that only the TL merges.

- **Worker startup is gated and retried, not fire-and-forget.** A fresh worktree is an untrusted path, so `hh_claude_trust` pre-seeds `~/.claude.json`'s `hasTrustDialogAccepted` for it (this pre-empts the "Bypass Permissions mode" warning — measured: successful spawns boot clean, no prompt). `hh_start_worker` then **retries `herdr agent start` up to 3×**: a freshly-created worktree pane is sometimes not yet at its shell prompt, so the first start fails instantly without launching Claude — the measured "every other spawn" failure (6/10 first-attempt, 10/10 with retry). Finally `hh_await_ready` polls `interactive_ready` (with a dormant send-keys fallback for the bypass prompt) **before** the task is delivered, so a task is never sent to a not-yet-interactive agent and lost.

- **Communication topology is enforced by the role prompts, not code:** PM talks only to TL and Eric; TL talks to Eric, PM, and developers; developers report up to the TL; the reviewer posts reviews in its own pane for Eric. Workers always push a `DONE`/`BLOCKED`/`NEEDS-REVIEW` message to the TL as their final action. **The backstop is automatic:** `team-task`/`team-worker` background `team-watch` (via `hh_backstop`), which does a two-phase wait (let the worker go `working`, then block until it settles) and, with `--notify <tl>`, pings the TL agent on completion — so the TL is woken without having to launch the watch itself.

- **Model tiers** map to difficulty: `opus` = hard/architectural/risky, `sonnet` = standard features, `haiku` = mechanical. **Sonnet is the default** — `team-task`/`team-worker` default to it when no tier is named (first arg isn't a known tier ⇒ it's the task); `opus`/`haiku` must be named, and `opus` prints a cost note. Rationale: Opus measured ~2–3× Sonnet working-tokens for often less output. The default + the role rule are the real levers (friction on an agent is weak); the tool does not hard-gate Opus — the TL stays autonomous.

- **Operating doctrine lives in the role prompts, backed by measured evidence** (see `CHANGELOG.md` 2026-12-12 and the originating writeups). Three rules the TL role encodes, worth preserving if you edit `roles/`: (1) **design and delegate, don't type** — the lead seat carries expensive context (a scaffold cost ~141k worker tokens vs ~250–400k from the lead), so the TL writes specs + reviews and workers implement, including scaffolds; (2) **decompose and parallelize by default**, solo only for a single tightly-coupled unit, landing a contract-first keystone (shared interfaces/schema) before fan-out; (3) **surface only material decisions** — PM/TL decide reversible/trivial things silently and escalate only scope/budget/privacy/irreversible calls. These are deliberate, not stylistic; keep the evidence attached when revising them.

- **Adversarial QE verifies behaviour from outside the code** (`roles/qe.md`). A QE's job is to *find failures*, working from the **issue as the contract** — **never the source** (reading the implementation validates what the code does, not what it should). Governed by the **QE Handoff Contract**, a two-sided agreement: the dev's side (code implemented + unit-tested, **system deployed at a known location**, issue states usage/golden-path/correct-output, black-box tool if standard tooling is insufficient, no known major defects) must be met before QE begins; QE's side (work from the issue only, verify independently, `[PASS]/[FAIL]/[WARN]` + evidence per expectation, message the dev for spec gaps, never rubber-stamp). **Hard gates:** not deployed → `[BLOCKED]: system not deployed`; no verifiable expectations in the issue → `[BLOCKED]: no agreement`; missing tool + standard tooling insufficient → message the dev first. **Scoping:** QE is a Sonnet agent whose cwd is `<repo>/qa/` — `hh_ensure_qe` renders `roles/qe.md` into `qa/CLAUDE.md` (the single source of truth, auto-loaded via cwd — **not** `--append-system-prompt-file` like other roles) and symlinks `../.env` for DB creds. The empty `qa/` is the isolation (QE uses it for black-box tools + reports). It runs with `--dangerously-skip-permissions` so it can execute verification tools unattended, and `team-guard`'s `qe` case blocks edits outside `qa/`. Key constraint when editing `roles/qe.md`: **state role/stance/contract/output format only, never a verification method** — an adversary that picks its own approach catches what the dev didn't anticipate. Caveat: cwd=`qa/` means Claude still auto-loads the repo-root `CLAUDE.md` as ambient context, so true source-isolation is role-enforced, not sandboxed.

- **Three team modes are roster *compositions*, not task-delivery** — each just boots a different set of agents **idle** (like `team-up`), and you drive them; none takes a task. All use the shared `hh_ensure_standing`/`hh_ensure_qe` helpers: `team-up` (PM+TL+Reviewer+QE, standing), `team-dev-qe` (one dev worker + QE — the day-to-day workhorse), `team-pm-dev-qe` (PM + one dev worker + QE). The two QE modes `exec` `team-worker <tier>` with **no task** to bring up a single idle dev (so no backstop is armed); the optional tier picks only the dev's model. In them there is no TL, so dev/QE coordinate directly and report to Eric. The QE Handoff Contract they follow lives in the role prompts, not in an injected task preamble. Whether the dev further decomposes into sub-agents is **left to the model** — the roles give no guidance on it.

## team-guard (role permission hook)

`bin/team-guard` is a Claude Code **PreToolUse hook** that hard-blocks tools a role may not use: PM and reviewer cannot Edit/Write; reviewer additionally cannot `git push`/`merge` or `gh pr merge`/`--approve`; QE may write only under `qa/`, never application source. It identifies the role by reading `~/.local/state/agent-team/roles/<HERDR_WORKSPACE_ID>`; an absent file means "not a team agent" and everything is allowed.

Note: **nothing writes that role-state file yet** — the header says `team-up`/`team-worker` should stamp it at start, but they don't, and the hook isn't registered in any settings. So the guard (including the QE edit-block) is currently **dormant**; QE's source-isolation is enforced by its role prompt and empty `qa/` cwd until the stamping + hook registration are wired.

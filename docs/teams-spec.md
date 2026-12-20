# Spec: independent teams

Status: **locked** (design agreed with Eric). **Everything is a team.** This replaces
the current model (a shared PM/TL/Reviewer/QE crew + a pool of loose dev workers); the
shared layer returns later as a deferred mode.

## Goal

Create one or more **teams** on the same repo, each working **independently** on the
codebase without colliding. Multiple teams run at once; there is no shared layer
above them.

## A team

A team is a self-contained unit of agents sharing one git worktree.

| Role | Required? | Does |
|------|-----------|------|
| Dev  | yes | edits source, owns the team branch |
| QE   | yes | verifies the deployed system from outside (black box), from the worktree's `qa/` |
| Reviewer | yes (new — added to every team) | reviews the Dev's changes; talks to the Dev (and a TL if one ever exists) |
| PM   | optional | coordinates; talks to Dev/QE/Reviewer |
| +more | future | dynamically-added Devs, other roles — designed-for, not built now |

## Requirements (fixed)

- R1 — creating a team spins up a unit that works independently on the codebase.
- R2 — a team = Dev + QE + Reviewer + optional PM + (future more).
- R3 — multiple teams on one repo at the same time.
- R4 — teams never collide (own branch/worktree, globally-unique names).
- R5 — no cross-team coordination for now; teams report to Eric directly.

## Team identity & idempotency

A team is identified by **(mode, name)**; `name` defaults to `default`.
`mode` = the composition (which roles), e.g. `dev+qe`, `dev+qe+pm`.

| You run | Result |
|---|---|
| mode X, no name | create `(X, default)` if absent; else **no-op** |
| mode X, `--name foo` | create `(X, foo)` — a new named team |
| mode Y (different), no name | create `(Y, default)` — a new team |

## Isolation — one in-tree worktree per team, members as tabs (Layout A)

- A team = **one herdr-managed git worktree** on **one branch**, placed **inside the
  project tree** via `herdr worktree create --path <repo>/worktrees/<teamkey>`. Members
  share it: Dev edits & deploys there, QE verifies that system from `./qa/`, Reviewer &
  PM read it. (Shared checkout → QE sees the Dev's uncommitted work.)
- **Why herdr-managed (not plain `git worktree add`):** herdr nests it under the repo's
  source-checkout **anchor node** (the fs shell Eric wants) and `herdr worktree remove`
  tears it down cleanly. `--path` puts the files in-tree, which was the only real
  objection to herdr worktrees.
- **In-tree, but git stays clean:** a nested worktree shows as untracked, so add the
  worktree parent (`worktrees/`) to **`.git/info/exclude`** — git's *local* ignore,
  **never committed**, so the project's tracked files are untouched and `git status`
  stays clean. (Confirmed: sibling/`~/.herdr` worktrees are invisible to status;
  in-tree ones need this one local exclude line.)
- **Members are tabs/panes** in the team's workspace, one agent each:
  Dev (cwd = worktree root), QE (cwd = `qa/`), Reviewer, PM (optional).

Resulting sidebar:

```
agent-team                 ← anchor: repo-root shell (filesystem work)
  AG_dq                    ← team "dq": in-tree worktree worktrees/dq, branch ag/dq
    ├─ dev        (tab)
    ├─ qe         (tab, cwd qa/)
    └─ review     (tab)
  AG_dq-foo                ← a named team, same shape
    └─ …
```

## Naming (globally unique, off the repo prefix)

`teamkey` = `<mode-abbr>` for a default team, `<mode-abbr>-<name>` for a named one
(`dq` = dev+qe, `dqp` = dev+qe+pm).

| thing | pattern | example |
|---|---|---|
| worktree dir (in-tree) | `<repo>/worktrees/<teamkey>` | `agent-team/worktrees/dq` |
| branch (one per team) | `<pfx>/<teamkey>` | `ag/dq`, `ag/dq-foo` |
| team workspace label | `<PFX>_<teamkey>` | `AG_dq`, `AG_dq-foo` |
| member tab / agent name | `<pfx>-<teamkey>-<role>` | `ag-dq-dev`, `ag-dq-qe`, `ag-dq-review`, `ag-dqp-pm` |

## Node layout (D2)

Anchor + nested teams + member tabs, as shown above. The **anchor** is the repo-root
source-checkout node (a real shell for filesystem work). Each **team** is one node
nested under it; each team's **members** are tabs under the team node. Eric chose this
(Layout A) over one-worktree-per-member so QE/Reviewer share the Dev's exact checkout.

## Lifecycle / commands

```
team-dev-qe     [opus|sonnet|haiku] [--name <id>]   # mode dev+qe        (Dev+QE+Reviewer)
team-pm-dev-qe  [opus|sonnet|haiku] [--name <id>]   # mode dev+qe+pm     (+PM)
team-ls                                             # list teams on this repo
team-rm <teamkey>                                   # herdr worktree remove (closes the node + its tabs, removes the in-tree worktree)
```

- Each create is idempotent on `(mode, name)` per the table above.
- `team-rm` resolves the teardown gap QE flagged: the unit of teardown is a team.
- Deferred (kept in the design, built later): the **shared management layer** — a
  PM + TL over **dynamically-created devs** (the old `team-up` crew + worker pool).
  Not the current model, but a wanted future *mode*, so naming/roster stay general
  enough to host it. Not retired — parked until the team basics are solid.

## Topology

Inside a team: Dev↔QE, Dev↔Reviewer, PM↔(Dev/QE/Reviewer) when present. Across teams:
none (R5). Everyone reports to Eric.

## Testing strategy (guard against regressions as modes grow)

Eric's concern: new capabilities break old ones silently. Layers, cheapest first:

| Layer | Tool | Covers | When |
|---|---|---|---|
| Unit | pytest + faked herdr | naming/identity, `(mode,name)` idempotency logic, teardown-path selection, roster composition | every change |
| Seam | pytest | the herdr choke point (`shell=False`, JSON parse) | every change |
| **Acceptance / behavioral (new)** | script vs **real herdr, NO agents** | create a team → assert exact nodes/labels/count + layout; re-run → **no-op**; `team-rm` → worktree + nodes gone | part of "done" / CI where herdr runs |
| Live E2E smoke | real `team-*` + real agents | the full start path (trust pre-seed, retry, await-ready) | before merging spawn-path changes |

The acceptance layer is the key addition: the structure/idempotency/teardown behaviour
most likely to regress gets an **automated** check that needs no Claude agents, so it's
fast and repeatable (a faked herdr can't catch the real seam; real agents are too slow
to run every time — this sits between).

## Extensibility (designed-for, not built now)

- New modes = new role compositions (config, not rearchitecture).
- **Mockup mode**: Dev + TL + PM only — no QE, no Reviewer, throwaway code (no review/QA).
- **Shared management layer**: PM + TL over dynamically-created devs (see Lifecycle).
- Dynamically-generated Devs within a team; adding members to a live team.
- A TL / cross-team layer (R5 says not yet; Reviewer↔TL wiring reserved).

## Implementation plan (phased)

First, **revert** the earlier flat/plain-git-worktree change (we now *want* the anchor):
restore `herdr.worktree_create` (with a `--path` arg), drop `gitutil.worktree_add/
worktree_path`. Keep the two bug fixes already made (PM `claude_trust`, QE "Opus" string).

| Phase | Work | Verify |
|---|---|---|
| 0. Revert | undo plain-git-worktree change; `herdr.worktree_create` gains `--path`; `.git/info/exclude` helper in `gitutil` | pytest green |
| 1. Identity | `naming`: `(mode,name)`→`teamkey`, labels/branch/agent names; mode→role list (dev+qe+review, +pm) | unit tests |
| 2. Create | `roster.ensure_team`: in-tree `worktree_create --path worktrees/<teamkey>`, exclude line, start member agents in tabs (Dev, QE@qa/, Reviewer, PM?); idempotent on existing team | acceptance (real herdr, no agents) |
| 3. Lifecycle | `team-ls`, `team-rm` (herdr worktree remove); repoint `team-dev-qe`/`team-pm-dev-qe` as mode entry points + `--name` | acceptance |
| 4. Roles | add `roles/reviewer` wiring into every team; update topology lines | — |
| 5. Tests | add the acceptance layer (create→assert nodes/tabs; re-run→no-op; rm→gone) | runs in CI-where-herdr |
| 6. Live smoke | real `team-dev-qe` in a throwaway repo: anchor + team + 3 member tabs, agents ready, `team-rm` clean | manual, per repo rule |
| 7. Docs | fold into `CLAUDE.md` + `CHANGELOG.md` | — |

Open before coding: QE's untested corners still apply (team-pm-dev-qe, reuse/idempotency,
main-checkout-already-open) — fold into the Phase 5 acceptance tests.

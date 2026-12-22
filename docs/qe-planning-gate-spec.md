# Spec: QE workflow — investigate, plan, verify

Status: current, 2026-12-21. Written by `ag-dq-dev` + `ag-dq-qe`.
Problem and learnings: see `docs/qe-planning-gate-issue.md`.

## The decision (what we landed on)
QE **investigates the feature freely first, then writes its test plan.** Nothing blocks it
from running things while it investigates. That a plan exists is confirmed by the
**reviewer**, not by a hard hook.

**Why — history worth keeping.** We first built a hard hook that blocked the QE from
running anything until it had written a plan. That backfired: `curl`/`psql` weren't allowed,
so the QE couldn't see how the feature actually behaved, and wrote plans *in ignorance* — one
demanded "per-state article counts" for a scraper that dedupes 7 overlapping feeds into a
single union (no per-state count exists). The fix is to let exploration come first. The only
hard rule that remains is the black-box write-boundary (below).

## 1 · Handoff — what the dev (and PM) give QE
Six things. The first is the floor QE starts from; the rest aim and equip its hunt.

1. **The known cases, with their expected results.** Concrete pairs: "this input → you
   should see this." Hand over *every* known case — the floor QE builds on, not the limit of
   what it tests. (More is better. The old mistake was treating these as the whole job.)
2. **Interface.** How the feature is called: inputs and outputs. Plus any documented test tools.
3. **Invariants — what must always stay true** (e.g. git stays clean, names unique, teardown
   leaves nothing). QE uses these to invent attacks.
4. **Risk surface — what the feature touches and where it's shaky** (e.g. shared git state,
   spawn timing, the prefix namespace). This aims QE's hunt; it is *not* how it was built.
5. **How to check each claim from the outside** — a specific observation via git / filesystem
   / herdr / DB / a tool (not the command's own output); non-destructive or with a cleanup;
   one that tells right from wrong. A claim with no outside check = a spec defect, flag it.
6. **A safe place to run, plus any tools** for the dangerous cases.

Not handed over: the implementation, or the known cases dressed up as "the complete test list."

## 2 · QE workflow: investigate → plan → verify
1. **Investigate.** Read the issue; discuss with the Dev (and PM if present); ask follow-up
   questions. Then explore the running product directly — `curl` the feature, query the DB,
   click the UI, read logs, run the provided tools — to learn what each output *means*.
2. **Plan.** Write `qa/SCENARIOS.md`, grounded in what you found: the handed cases **plus** the
   cases you add (positive, negative, corner, partial/dirty state, concurrency, residue, and
   at least one failure specific to *this* feature).
3. **Verify.** Run every case; report results (to the Dev / Linear) by case number.

`SCENARIOS.md` rows — `<n>. <severity> | <what you do> | <what should happen + how you check it>`:
```
1. P0 | run team-dev-qe --name foo | 3 worktrees exist — git worktree list shows dq-foo{,-qe,-review}
2. P1 | run it again, same name     | no-op; still exactly those 3
3. P0 | team-rm dq-foo              | all 3 gone — no worktrees, branches, or lines left
```
**severity (3 levels):** `P0` blocks the merge · `P1` blocks the ship · `P2` tracked, doesn't block.

## 2a · The standard of evidence — a specific check on every available value
Added 2026-12-21 after the PR #75 run (below). The QE passed PR #75 on an **aggregate**: it matched
`articles_found=70` to its own summed feed counts (70) and never matched a single live article to a
single DB row. A matching total is a coincidence — it proves nothing about *which* items. Asked, the
QE was honest: *"the cheap check is the one I took."* That is the real force at work — **the model is
lazy**: whatever floor a rule sets, it hugs. A better-worded rule just relocates the floor.

So the rule is not a per-feature checklist (data rule, UI rule, …) — laziness defeats those. It is one
general **standard of evidence**, feature-agnostic:
- Evidence is a **specific check on a specific value** — for one concrete value the system produced,
  an assertion of what it *should* be, re-runnable, that tells right from wrong.
- The expected value is **established independently of the system** — *read* from an outside source
  **or** *derived* from known inputs. Never read back from the system's own output.
- **Every available value is checked and shown**, not a sample. 1 is the floor (only when the set holds
  one); the whole set is the goal. Both values appear in the report as real strings.
- Banned as proof: counts, totals, the system's own word, and **tallies of matches ("10/10 matched")** —
  a tally is itself a count no one can re-check.

Enforcement is the **reviewer**, not a hook (a hook can't judge evidence quality): it grades every
P0/golden-path claim on two axes — *specific* (pick one shown value, reproduce the expected by reading
or re-deriving, confirm it equals the observed) and *complete* (all available values shown, not a
sample) — and withholds sign-off if either fails. Encoded in `roles/qe.md`, `roles/reviewer.md`,
`roles/developer.md` (the dev declares the unit of correctness, the full value set, and how each
expected value is established), and the `SCENARIOS.md` template.

## 3 · The one hard rule — black-box write-boundary (`team-guard` hook)
The QE is black-box: it tests the product from the outside and **writes only under its `qa/`
dir, never the application source.** The `team-guard` PreToolUse hook enforces this (it
canonicalizes the path — resolving `..`/symlinks — and requires the target inside `qa/`; a
`/qa/` substring match was escapable and is fixed). This is the *only* hard gate on the QE —
there is no plan-gate.

## What's enforced vs trusted
- **Hook-enforced:** the QE writes only under `qa/` (black-box isolation). Proven to fire and
  block even under `--dangerously-skip-permissions`, in a real herdr pane.
- **Reviewer-confirmed (not hook):** a test plan exists (`qa/SCENARIOS.md`) and results cover
  it. The reviewer checks this at sign-off.
- **Role-guided:** investigate-before-planning, black-box method, the must-cover categories.

## Build notes
- `team-guard` (qe case): the write-boundary only. Stamped per QE at spawn
  (`roster.ensure_team` / `ensure_qe`), installed via a rendered `--settings` file.
- `qa/SCENARIOS.template.md` seeded into each QE's `qa/` at spawn (from `roles/`).
- Tests: `tests/test_guard.py` (write-boundary + escape vectors), acceptance test (template
  seeded, QE stamped, teardown clears the stamp). Role wording in `roles/qe.md` + the handoff
  in `roles/developer.md` / `roles/pm.md`; the plan-exists check in `roles/reviewer.md`.

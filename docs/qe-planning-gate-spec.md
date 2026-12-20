# Spec: QE planning gate (artifact-grounded state machine)

Status: **DRAFT — for Eric's review 2026-12-20** · Co-developed by `ag-dq-dev` + `ag-dq-qe` (overnight)
Problem: see `docs/qe-planning-gate-issue.md`.

## Goal — two independent levers
1. **Force a plan to exist, and be run** (the *gate*): make it structurally impossible to
   start verifying before writing a test plan — and impossible to declare done with
   planned-but-unrun cases. Still allow a little exploration first, because poking is how
   real corner cases surface.
2. **Make a good plan possible** (the *handoff contract*): the dev (and PM) hand QE the
   **expected situations with expected results** (plus interface, risk surface, oracle,
   safe env). That handed list is the **floor**; QE **adds** the cases the dev didn't
   think of; the **union is the plan**.

**The model is additive, floor-plus-hunt:**
- Dev hands a list of expected situations + expected results.
- QE adds the cases the dev didn't enumerate — **positive, negative, AND corner**: valid
  paths the dev didn't list, bad inputs, partial/dirty state, concurrency, residue.
- QE tests **black-box** — from outside, through the interface, against the contract,
  **never reading source**. This is the standing method, not an option.
- Dev's list + QE's added list = **the plan**.
- QE executes the whole plan; the reconciliation gate closes it.

QE does **not** re-derive the dev's cases, and there is **no "gap/diff" to hunt** — it is
additive, not a cross-check. The protective axis is **floor-vs-scope:** the dev's cases
are the floor, QE's added cases are the hunt above it; the failure to prevent is *stopping
at the floor*, not *having* one. **QE's finding: the handoff is the bigger lever.** Both
ship together.

## Non-goals
- Guaranteeing a *good* plan outright. Layers raise the ceiling — the handoff gives a
  solid floor, the gate + reconciliation force a plan that exists and is fully run, a
  human/peer read is the final quality check. No layer alone guarantees quality.
- Turning on the rest of `team-guard` (PM/reviewer no-edit, QE-no-source-write). Real, but
  ships **separately** with its own verification. This spec is the scenarios gate only.

## What the dev (and PM) give QE — the handoff contract (the biggest quality lever)
The real failure was **not** *having* E1–E4 — it was handing them over **as the scope
(ceiling)**, so QE ran them and stopped. Fix: **forbid stopping at the floor, not delete
the floor.** Expected situations *with results* are **required** — they are the oracle made
concrete and the "agreement" that QE's own `[BLOCKED]: no agreement` gate demands.

**The dev (and PM) give QE, in the issue/contract:**
1. **Interface** — call shape, inputs, outputs. The edge of the black box.
2. **Expected situations WITH expected results** — the known cases where input *and*
   observable are both understood, as concrete `input → expected observable`. This is the
   floor QE carries into the plan, and the agreement. (Optionally: the properties that
   must stay true — "git stays clean", "names unique", "zero residue" — as seeds for QE's
   added cases. Just inputs that help QE hunt; not something QE diffs or re-derives.)
3. **Risk surface** — what the feature *touches* and what's fragile ("mutates shared git
   state", "depends on spawn timing", "lives in the prefix namespace"). Aims QE's added
   hunt. A risk hint, **not** how it was built — method kills independence.
4. **Oracle per claimed behavior — a SPECIFIC observation, not just "an observable
   exists"** (too weak). Each must be:
   - **Independent of the SUT's self-report** — not the command's own stdout (idempotency
     uses a git/fs count, never the `• no-op` print).
   - **Non-destructive, or paired with an independent residue sweep** — "the line is gone"
     is not teardown-correct; sweep branches + worktree metadata + state files.
   - **Discriminating, not merely present** — a bare count passes on correct-count /
     wrong-labels; the observation must separate right from wrong.
   - **Hazards flagged:** COMBINATION-only behaviors (commit crossing worktrees needs
     dev-commit ∘ reviewer-read composed) and TIMING-window behaviors (spawn readiness)
     are called out as hazards to plan around.
   A behavior with no such observation → the dev flags it a **spec defect up front.**
5. **Safe env + clearance + tools** — a sandbox and go-ahead for the dangerous cases
   (concurrency, partial teardown, collision with a live team) and any black-box tool
   standard bash can't reach. *QE won't plan what it can't safely run.*

**The dev does NOT give:** the implementation, or the expected situations framed as the
complete scope. (The expected results ARE given — as the floor.)

## Design — the state machine
State is **derived from artifacts on disk**, never a flag the agent sets for itself (a
self-set flag can be skipped straight to "done"). `team-guard` recomputes state each tool
call and allows/blocks accordingly.

| State | Detected by | Allowed | Blocked |
|---|---|---|---|
| **EXPLORE** | no valid `qa/SCENARIOS.md` | teammate messaging (`herdr agent prompt/read`) always; up to **N** other commands (recon) | commands past N |
| **VERIFY** | valid `qa/SCENARIOS.md` exists | everything — run the plan, report by scenario id | — |

- **Transition EXPLORE → VERIFY = writing a well-formed `SCENARIOS.md`.** Authoring needs
  **no Bash** (Read the contract, Write the plan), so the gate costs zero legitimate work.
- **ALIGN** (pre-deploy: confirm testable, get the handoff) is the always-allowed messaging.

### Exploration budget
A counter the hook bumps on each gated command while in EXPLORE. At `> N` with no valid
plan → block: "exploration budget spent — write `qa/SCENARIOS.md`." Messaging is exempt.
- **[QE-OPEN]** N (proposed **15**); what counts (proposal: every Bash call except messaging).
- **[QE-OPEN]** counter-reset attacks (write-then-delete a shell plan; per-turn reset;
  burning the budget on no-ops). QE is red-teaming these; hardening lands here.

### Reconciliation gate (forces the whole plan to be RUN)
Writing a plan isn't enough — QE must *run* all of it, or "planned 10 cases" quietly
becomes "ran the floor" (the original failure in a new place). So **every `Sn` must carry
a recorded result before QE can declare done** — `Sn | … | PASS/FAIL/SKIP+reason`. A
closing check (shape-checkable: no `Sn` without a verdict) flags any planned-but-unrun
case. This is the "and be run" half of the gate.

## `team-guard` qe-case logic (sketch — to harden with QE)
```sh
# Only fires when the role-state stamp says this workspace is a QE (else allow all).
echo "$CMD" | grep -qE '^herdr agent (prompt|read) ' && exit 0     # messaging: always
SC="$QA/SCENARIOS.md"
if plan_valid "$SC"; then exit 0; fi                               # VERIFY: allow all
n=$(bump_counter); [ "$n" -le "$N" ] && exit 0                     # EXPLORE: bounded recon
block "exploration budget ($N) spent — write qa/SCENARIOS.md before more commands"

# plan_valid: file exists; the handed floor present; all hunt-category headers present;
#   >= N scenario lines (^S[0-9]+ *\|) = floor + >=3 added. Shape+count only — NOT quality.
```

## `qa/SCENARIOS.md` format
Fixed shape so the gate can check it and the report can cite ids:
```
## handed              (dev/PM expected situations + expected results — carried in; the floor)
S1 | setup | action | expected | <result: PASS/FAIL/SKIP+reason, filled at run>
## added-positive      (QE: valid paths the dev didn't enumerate)
S2 | ... | ... | ... | <result>
## negatives / bad inputs
## corners / boundaries
## partial / dirty state
## concurrency
## residue / teardown
## looks-right-but-isnt
```
- `handed` = the dev's expected situations with results, carried in verbatim — the floor.
- The other categories are **QE's added cases** (positive, negative, corner) — the hunt
  above the floor. **All QE cases are black-box: through the interface, never reading source.**
- **Divergence rule:** ≥3 added cases the handoff never stated. Mechanical minimum count;
  quality stays role- and human-checked.
- **Reconciliation:** every `Sn` (handed *and* added) carries a result; no silent drop.
- **[QE-OPEN]** final category list + minimum count.

## Wiring (the spawn-path change — gets a live smoke)
1. **Stamp role-state at spawn.** `roster.ensure_team`'s member loop already holds
   `(role, workspace-id)` — write `~/.local/state/agent-team/roles/<ws> = role`; delete in
   `remove_team`. Cheap.
2. **Register the hook, scoped to members.** Preferred: `claude --settings <file>` per
   member in `agent_start` (confirm the flag). Fallback: repo `.claude/settings.json` —
   safe because `team-guard` no-ops with no role stamp, but it also loads in Eric's in-repo
   sessions, so scoped is preferred.
3. **Staged:** only the qe scenarios rule is active; other `team-guard` rules stay off.

## What this guarantees — and doesn't
- **Guaranteed:** a QE cannot run verification without first producing a shaped plan
  (entry gate), and cannot declare done with planned-but-unrun cases (reconciliation gate).
  Both failures — "skipped planning" and "stopped at the floor" — become structural.
- **Not guaranteed:** that the plan is *good*. A shaped-but-shallow plan still passes the
  shape check. Raised (not guaranteed) by: the solid handed floor, QE's added-case
  requirement, the sharpened oracle bar, and reconciliation. Final catch is a human read.
- **Dependency:** the gate is only real if stamp + registration fire. Silent failure →
  soft without noticing → must be proven (below).

## Verification plan
- Unit: pure parts — `plan_valid` shape/count; state derivation from disk.
- Acceptance (real herdr, no agents): role-state stamped at spawn; removed on teardown.
- **Live smoke (required — spawn-path change):** spawn a team; QE **blocked** with no
  plan, **allowed** after a valid plan, budget stops runaway recon, reconciliation flags
  an unrun `Sn`.
- **QE self-adversarial:** QE attacks its own gate (the bypasses it listed); a working
  bypass is a bug to fix before merge.

## Implementation plan (after review)
1. `plan_valid` + counter + reconciliation check in `bin/team-guard` (qe case), staged on.
2. Role-state stamp in `roster`/`startup`; cleanup in `remove_team`.
3. Hook registration scoped to members (confirm `--settings`).
4. `qa/SCENARIOS.md` template (handed floor + added categories + result column) + `roles/qe.md` wording.
5. **Rewrite the dev→QE handoff contract in the role files:**
   - `roles/developer.md` + `roles/pm.md` ("what you give QE"): interface + **expected
     situations WITH expected results** (the floor) + risk surface + **sharpened oracle**
     (specific / independent of SUT self-report / non-destructive-or-residue-swept /
     discriminating; hazard-flag combination + timing) + safe env. Flag any claim without
     such an oracle as a spec defect.
   - `roles/qe.md`: the handed list is the **floor, not the scope** — carry it in, **add**
     the cases the dev missed — **positive (unlisted valid paths), negative, and corner**
     (bad inputs, partial/dirty, concurrency, residue) — all tested **black-box, through
     the interface, never reading source** (the standing method). The **union is the
     plan**; execute all of it; **reconcile every `Sn`**. `[BLOCKED]: no agreement` if no
     expected-situations-with-results; `[BLOCKED]: weak/absent oracle` (spec defect) rather
     than guessing. (No re-deriving the dev's cases; no diff.)
6. Tests (unit + acceptance), then live smoke + QE self-adversarial pass.
7. Changelog + fold both decisions (gate + handoff) into `docs/teams-spec.md`.

## Open decisions for Eric
- **D1** Budget N (proposed 15) — or a different stop mechanism than a count?
- **D2** Confirm staging (scenarios gate only first) vs. all of `team-guard` on now.
- **D3** Final category list + minimum scenario count.
- **D4** Scope: teams only now, or also the deferred standing/pool QE?
- **D5** Adopt the handoff redesign — dev hands **expected situations with results** (the
  floor), QE **adds** the missed cases (union = plan), the sharpened oracle bar, and the
  reconciliation gate. Rewrites the dev→QE contract in `developer.md`/`pm.md`/`qe.md`.

## Confidence
- Enforces explore → plan → verify order, and plan-is-fully-run: **high** (artifact-grounded).
- Prevents the exact failures (skipped planning; stopped at the floor): **high.**
- Raises plan quality: **moderate–good** — solid handed floor + required added cases +
  sharpened oracle + reconciliation are real lifts; still not a guarantee, human read final.
- Wiring lands without spawn-path regressions: **medium** until the live smoke — the
  historically bug-prone seam.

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
   floor QE carries into the plan, and the agreement. **Hand *all* of them — more floor is
   better; withholding a known case loses the agreement and shrinks the floor.** The count
   was never the problem (last time's four were a fine floor); framing them as the whole
   *scope* was. (Optionally: the properties that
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
| **EXPLORE** | no valid `qa/SCENARIOS.md` | **read-only** recon (ls, git log/status/diff, `herdr … list/get`, cat, grep) + alignment messaging | **any mutation** (create/remove/run/write/rm) |
| **VERIFY** | valid `qa/SCENARIOS.md` exists | everything — run the plan, report by scenario id | — |

- **Transition EXPLORE → VERIFY = writing a well-formed `SCENARIOS.md`.** Authoring needs
  **no Bash** (Read the contract, Write the plan), so the gate costs zero legitimate work.
- **ALIGN** (pre-deploy: confirm testable, get the handoff) is the always-allowed messaging.

### Mutation gate (replaces the per-command budget — QE's red-team)
**Decision: scrap the budget; meter mutations, not commands.** A count is the wrong
variable and a weak mechanism:
- It only binds in EXPLORE, which QE leaves at will by writing a shape-passing plan — N
  barely matters.
- The counter must persist across fresh per-call hook processes (fragile under skip-perms),
  and "a command" isn't a real unit (one bash call can loop over 100 ops).
- A messaging exemption becomes verification-by-proxy (ask the dev to run commands).
- Above all: the danger before planning is **state change**, not command count — ten reads
  are harmless, one `team-rm` is catastrophic; a counter treats them equal.

So **EXPLORE allows reads, zero mutations**; writing a valid `SCENARIOS.md` is the only
thing that unlocks mutations (VERIFY). This gives Eric's "poke before planning" (read the
deployed state + the contract freely) while metering the variable that matters.
- **Consequence [D1 for Eric]:** pre-plan exploration is **read-only** — QE can *inspect*
  the system, not *run* it, until a plan exists; all system-exercising happens in VERIFY.
  (If you want QE to run throwaway experiments pre-plan, that needs a sandbox carve-out.)
- **Caveat:** read-vs-mutate by grep is imperfect (`curl` side effects, `$(...)`, write-y
  scripts). It **fails safe** — an unclassifiable command is treated as a mutation and
  blocked in EXPLORE (annoying at worst, never dangerous). Far smaller blast radius than a
  miscounted budget.

### Reconciliation gate (forces the whole plan to be RUN)
Writing a plan isn't enough — QE must *run* all of it, or "planned 10 cases" quietly
becomes "ran the floor" (the original failure in a new place). So **every `Sn` must carry
a recorded result before QE can declare done** — `Sn | … | PASS/FAIL/SKIP+reason`. A
closing check (shape-checkable: no `Sn` without a verdict) flags any planned-but-unrun
case. This is the "and be run" half of the gate.

**Freeze the plan at transition (QE's catch).** Otherwise QE can *shrink* `SCENARIOS.md`
after entering VERIFY — run four easy cases, trim the plan to those four, reconcile
"green." At EXPLORE→VERIFY the hook snapshots the plan into its **own state dir** (not
`qa/`, which QE can edit) and reconciles the final report against that **frozen** copy.
Adding cases later is encouraged; the freeze only stops **shrinking** below what was
planned. State is also **recomputed from artifacts every call, never latched**, so
write-then-delete a plan just drops back to EXPLORE (reads only).

**Threat model (honest):** this defends against the realistic failure — an agent skipping
or stopping-short under *momentum*. A *malicious* agent running with `--skip-permissions`
can defeat almost any self-hosted gate (e.g. `rm` the hook's state dir). That's out of
scope; the hardening here puts the bar well past accidental/lazy skipping, which is the
actual problem. The residual lazy attack — write a junk-but-well-formed plan and leave it —
is caught by the shape check + reconciliation-against-frozen + the human read, not by any
counter.

## `team-guard` qe-case logic (sketch — to harden with QE)
```sh
# Only fires when the role-state stamp says this workspace is a QE (else allow all).
echo "$CMD" | grep -qE '^herdr agent (prompt|read) ' && exit 0   # alignment messaging: always
SC="$QA/SCENARIOS.md"
if plan_valid "$SC"; then exit 0; fi                             # VERIFY: mutations allowed
is_read_only "$CMD" && exit 0                                    # EXPLORE: reads allowed
block "no mutations before a plan — write qa/SCENARIOS.md (reads are fine meanwhile)"

# is_read_only: allowlist (ls, cat, grep, find, wc, git log/status/diff/show,
#   herdr *(list|get)); anything unclassifiable => treated as a mutation (fails safe).
# plan_valid: file exists; handed floor + all hunt-category headers; >= floor+3 scenario
#   lines (^S[0-9]+ *\|). Shape+count only — NOT quality (role + human read).
# On first valid plan: snapshot SCENARIOS.md into the hook's own state dir (frozen);
#   the closing reconciliation compares the final report to that frozen copy.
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
  plan, **allowed** after a valid plan, a mutation in EXPLORE is blocked, reconciliation flags
  an unrun `Sn`.
- **QE self-adversarial:** QE attacks its own gate (the bypasses it listed); a working
  bypass is a bug to fix before merge.

## Implementation plan (after review)
1. `plan_valid` + `is_read_only` (mutation gate) + plan-freeze + reconciliation check in `bin/team-guard` (qe case), staged on.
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
- **D1** Adopt the **mutation gate** (reads free, zero mutations until a plan) in place of
  a command budget (QE's red-team killed the counter)? Consequence: pre-plan exploration is
  read-only — inspect, not run. Fine, or do you want a sandbox carve-out so QE can run
  throwaway experiments before planning?
- **D2** Confirm staging (scenarios gate only first) vs. all of `team-guard` on now.
- **D3** Final category list + minimum scenario count.
- **D4** Scope: teams only now, or also the deferred standing/pool QE?
- **D5** Adopt the handoff redesign — dev hands **expected situations with results** (the
  floor), QE **adds** the missed cases (union = plan), the sharpened oracle bar, and the
  reconciliation gate. Rewrites the dev→QE contract in `developer.md`/`pm.md`/`qe.md`.

## Appendix — a worked handoff (what I'd send QE for the team-layout feature)
This is the shape of the dev→QE handoff under the new contract. Note it is *not* an
E1–E4 pass/fail script; it's floor + the material QE needs to hunt above it.

> **Feature:** one git worktree per team member (each its own herdr line).
>
> **Interface.** From the repo root `/Users/eric/projects/agent-team`:
> `team-dev-qe [opus|sonnet|haiku] [--name <id>]` creates a dev+qe team;
> `team-ls` lists; `team-rm <teamkey>` tears down. teamkey = `dq` / `dq-<id>`.
>
> **Expected situations + results (the floor — ALL I know; replay these, don't stop here):**
> - `team-dev-qe --name foo` → 3 linked worktrees `worktrees/dq-foo{,-qe,-review}` on
>   branches `ag/dq-foo{,-qe,-review}`, 3 workspaces `AG_dq-foo{,_qe,_review}`, one agent
>   each; the QE agent's cwd ends in `/qa`.
> - commit in the dev worktree → the reviewer worktree sees it via git, no push; an
>   uncommitted change does not.
> - run it again, same name → no-op, still exactly those 3.
> - `team-rm dq-foo` → all 3 worktrees, workspaces, and branches gone.
>
> *(That's the full known set — the same four as last time's E1–E4, handed now as the
> floor, not the scope. Hand every known situation; more floor is better, never fewer.)*
>
> **Risk surface (aim your hunt, not how it's built):** mutates shared git state
> (worktrees + branches); depends on herdr spawn timing; lives in the 2-letter prefix
> namespace (repos can collide); teardown must leave **zero** residue (branches lingered
> in a past bug).
>
> **Oracle per claim (specific, independent, non-destructive/swept, discriminating):**
> - worktree-per-member → `git -C <repo> worktree list` (NOT the command's stdout) shows 3
>   linked worktrees at the exact paths+branches (discriminates count *and* labels).
> - isolation → commit in the dev worktree; `git -C <review-wt> log <devbranch>` shows it,
>   uncommitted does not. *(HAZARD: combination oracle — needs commit ∘ cross-read.)*
> - zero residue → sweep `git worktree list` + `git branch --list 'ag/dq-foo*'` +
>   `ls worktrees/` (non-destructive residue sweep).
> - QE cwd → the `cwd` field in `herdr agent list` (independent of any SUT print).
> *(HAZARD: spawn readiness is a timing window.)*
>
> **Safe env + clearance:** use a throwaway `--name`; a scratch repo in `/tmp` is fine for
> destructive cases; you're cleared to spawn/tear down teams; bash + git + `herdr` suffice.
>
> **Not given:** the implementation, and no exhaustive pass/fail list framed as the scope.

QE carries those three floor situations in, then **adds** (black-box): name collision with
a live team, a `--name` with a slash, partial teardown (one member worktree removed by
hand), two teams racing on the same name, a repo sharing the prefix, etc. — the union is
the plan.

## Confidence
- Enforces explore → plan → verify order, and plan-is-fully-run: **high** (artifact-grounded).
- Prevents the exact failures (skipped planning; stopped at the floor): **high.**
- Raises plan quality: **moderate–good** — solid handed floor + required added cases +
  sharpened oracle + reconciliation are real lifts; still not a guarantee, human read final.
- Wiring lands without spawn-path regressions: **medium** until the live smoke — the
  historically bug-prone seam.

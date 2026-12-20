# Spec: QE planning gate (artifact-grounded state machine)

Status: **DRAFT — for Eric's review 2026-12-20** · Co-developed by `ag-dq-dev` + `ag-dq-qe` (overnight)
Problem + learnings: see `docs/qe-planning-gate-issue.md`. This is the consolidated spec;
it supersedes the mid-debate detours (see "Retracted" below).

## Goal — two independent levers
1. **The gate** — force a plan to *exist* and *be fully run*: impossible to start verifying
   before a plan exists, impossible to declare done with planned-but-unrun cases.
2. **The handoff contract** — make a *good* plan possible: what the dev (and PM) hand QE
   decides whether adversarial planning can even happen.

**Additive, floor-plus-hunt.** Dev+PM hand the expected situations **with expected
results** (the floor). QE **adds** the cases they missed — positive, negative, corner —
all black-box. Floor + additions = the plan; QE runs all of it. The protective axis is
**floor-vs-scope**: keep the results, forbid *stopping* at them. No re-deriving the dev's
cases, no diff. QE's finding: the handoff is the bigger lever. Both ship together.

## Retracted (must NOT reappear — mid-debate wrong turns Eric/QE scrapped)
- ❌ "Withhold expected results" / "no pass-fail checklist." Dev+PM DO hand situations
  **with results** — the agreement floor that satisfies QE's own `no-agreement` gate.
- ❌ "QE derives invariants first, then diffs the dev's list / the gap is where bugs hide."
  It's additive, not a cross-check.
- ❌ "Per-command exploration budget with an N." Replaced by a read/mutate gate.

## Non-goals
- Guaranteeing a *good* plan by machine — see **Completeness review** (a hook forces
  existence + execution, not adversarial quality).
- Turning on the rest of `team-guard`. Ships **separately**, staged; this is the QE gate only.

## 1 · Handoff — what the dev (and PM) give QE
- **Expected situations WITH results** — concrete `input → expected observable` for every
  known case. The **floor, not the scope.** Hand **all** of them — more floor is better;
  withholding a known case loses the agreement and shrinks the floor. (The count was never
  the problem; framing them as the whole scope was.)
- **Interface** — call shape, inputs, outputs.
- **Invariants** — what must stay true ("git stays clean", "names globally unique", "zero
  residue after teardown"). Properties, handed as inputs; QE does not diff or re-derive them.
- **Risk surface** — what the feature *touches* / was fragile ("mutates shared git state",
  "depends on spawn timing", "lives in the prefix namespace"). Aims the hunt. **Not** the method.
- **Oracle per claim** — a *specific* observation that is: **independent of the SUT's own
  output** (not the command's stdout); **non-destructive, or paired with a residue sweep**;
  **discriminating** (separates right from wrong, not merely "present"). **Hazards flagged:**
  combination-only and timing-window observables. **Hazard-only action (QE's catch):** if a
  behavior's *only* oracle is hazardous (destructive / combination / timing), the dev must
  supply a safe or independent alternative; absent that it defaults to **WARN** (not a silent
  PASS). **No external observable at all → the dev flags a spec defect up front.**
- **Safe env + black-box tools** — sandbox + clearance for the dangerous cases
  (concurrency, partial teardown, collision with a live team) and any tool bash can't reach.
- **Not given:** the implementation; the situations framed as the complete scope.

## 2 · Planning — QE side
- **Inbound task = enter planning.** Treat the handoff as **input, never scope**.
- **Plan = handed situations + QE-added POSITIVE / NEGATIVE / CORNER cases.** Additive — no
  re-derive, no diff.
- **Black-box is the standing method** — from outside, through the interface, never reading
  source. Not an option.
- **`SCENARIOS.md`:** the fixed categories are **non-exhaustive prompts** (N/A-with-reason
  allowed) **plus one mandatory, non-N/A box: "feature-specific failure modes."** Each row:
  `Sn | action | expected observable | oracle | severity`. **Results are NOT on the Sn
  line** (the plan is frozen) — they go in a separate **RESULTS block** (below).
- **Re-verify lifecycle (after a fix):** re-run the **same frozen plan as a regression**,
  **plus** new `Sn` for the fix (which re-freeze and re-review). Don't start a blank plan.

### `qa/SCENARIOS.md` format
```
## handed              (dev/PM situations+results, carried in — the floor; ALL of them)
S1 | action | expected observable | oracle | sev
## added: positive     (valid paths the dev didn't enumerate)   — prompt
## added: negative     (bad inputs)                             — prompt
## added: corner       (boundaries)                             — prompt
## partial / dirty state                                        — prompt
## concurrency                                                  — prompt
## residue / teardown                                           — prompt
## feature-specific failure modes   — MANDATORY, must be non-N/A (>=1 real Sn)

## RESULTS             (the ONLY mutable part — filled at run)
S1: PASS/FAIL/WARN/SKIP | evidence
```
- Plan rows (`Sn | …`) are the **frozen definitions**: id, action, observable, oracle, severity.
- Prompts may be `N/A — reason`; the **feature-specific** box may not.
- `oracle` = the specific independent observation; `sev` = P0–P3, set at plan time.
- **Results live only in the RESULTS block** — never written onto the frozen `Sn` lines
  (the plan is snapshotted outside `qa/` at transition; see Reconciliation).

## 3 · The gate — state machine (`team-guard` PreToolUse hook)
State is **recomputed from artifacts every call, never latched.**

| State | Detected by | Allowed | Blocked |
|---|---|---|---|
| **EXPLORE** | no valid plan | **reads** (allowlist) + alignment messaging | **any mutation** |
| **FROZEN-AWAITING-REVIEW** | plan shape-valid + frozen, no review token yet | reads + messaging | **any mutation** |
| **VERIFY** | frozen plan **and** matching review token | everything — run the plan | — |

- **Transition is two steps, so the review can't be skipped:**
  1. `SCENARIOS.md` becomes shape-valid → the hook **freezes** it (snapshot/hash into its
     **own state dir, outside `qa/`**). Mutations still blocked (awaiting review).
  2. The reviewer's **approval token** (matching the frozen hash) appears → VERIFY unlocks.
- **Read/mutate gate** (replaces the scrapped budget — it meters *state change*, the real
  danger, not command count): EXPLORE allows an allowlist of read-only commands (`ls`,
  `cat`, `grep`, `find`, `git log/status/diff/show`, `herdr … list/get`); anything
  unclassifiable is treated as a **mutation** and blocked (**fails safe**). Gives "poke
  before planning" as read-only inspection; running happens in VERIFY.

```sh
# Fires only for a QE workspace (role-state). See "Silent-soft defenses" for fail-closed.
echo "$CMD" | grep -qE '^herdr agent (prompt|read) ' && exit 0   # alignment messaging
frozen_plan_ok && review_token_ok && exit 0                      # VERIFY: mutations allowed
is_read_only "$CMD" && exit 0                                    # EXPLORE / awaiting review: reads
block "no mutations until the plan is frozen AND the completeness review is signed off"
```

## 4 · Reconciliation — closing gate
At EXPLORE→VERIFY the hook snapshots the **`Sn` definitions** (id|action|observable|oracle|
severity) into its own state dir, **outside `qa/`** — authoritative and immutable. QE then
runs the plan and fills the **RESULTS block** in the working `qa/SCENARIOS.md`
(`Sn: verdict | evidence`). The closing gate **reconciles the RESULTS `Sn`-set against the
FROZEN `Sn`-set** — every frozen `Sn` must have a result (PASS/FAIL/WARN/SKIP+reason), **no
silent drop.** Because the source of truth is the frozen snapshot (not the editable working
file): QE can't shrink the plan to pass, and **severity is read from the frozen copy** so it
can't be downgraded post-hoc. Adding new cases later is encouraged; only shrinking below the
frozen set is caught.

**SKIP is not a free pass (QE's catch).** "Every `Sn` carries a result" is hollow if `SKIP`
is self-granted — a QE could mark all added cases `SKIP(ran out of time)` and pass having
tested only the floor (stopping-at-the-floor with paperwork). So: a **P0/P1 `Sn` cannot be
`SKIP`'d** without an **approval token** (reviewer/Eric, written outside `qa/`, bound to the
frozen hash); an unapproved P0/P1 `SKIP` reconciles as **FAIL**. P2/P3 may `SKIP` with a
logged reason. SKIP is an approved exception, never a self-serve checkbox.

## 5 · Severity → consequence
- **P0** blocks merge / hard-stop / escalate · **P1** blocks ship · **P2** tracked,
  non-blocking · **P3** logged.
- The **highest-severity FAIL sets the gate.** Severity = **consequence** (not who authored
  the case), **assigned at plan time and frozen** with the plan.
- **[D]** 4 levels (P0–P3) vs 3.

## 6 · Can't gate quality → completeness review (required, token-gated)
A hook forces a plan to *exist* and be *run*; it cannot force *good, adversarial* scenarios
(a shaped-but-shallow plan passes the shape check). So **before VERIFY a reviewer (human or
second agent) reviews `SCENARIOS.md`**: does it actually hunt, is the mandatory failure-modes
box real, **and are the severities sane** — an easy-pass QE rates everything P3, so the
reviewer sanity-checks severity, not just coverage.
- **Mechanism, not honor system (QE's catch):** the reviewer writes a machine-readable
  **approval token outside `qa/`** (reviewer-controlled / hook state dir), bound to the
  frozen plan hash; it is **part of the EXPLORE→VERIFY transition condition** (§3). If the
  QE can write the token, it forges its own sign-off — so QE must be **unable** to write it.
- **[D] Integrity dependency:** that requires either the `qe` **write-boundary** rule (no
  writes outside `qa/`) active, or a reviewer-only channel — so staging "scenarios rule
  only" may need the write-boundary rule on too. For Eric.
- **[D]** who reviews (Eric / a second agent).

## 7 · Silent-soft defenses (the gate failing to fire, undetected)
- **Skip-perms behavior — POC-VERIFIED 2026-12-20 (gating risk #1 retired).** A minimal
  PreToolUse hook was run against headless `claude --dangerously-skip-permissions`: it both
  **fired** (stdin showed `"permission_mode":"bypassPermissions"`) **and blocked** a tool
  call (`exit 2` → the model reported *"The command was blocked by a PreToolUse hook"*). So
  the enforcement model holds under skip-perms. Keep a **liveness canary per deploy** (below)
  so a future Claude change can't silently break it. *Plan B if it ever regresses:* run the
  QE **without** skip-perms behind a pre-approved read allowlist (hook still gates mutations)
  — documented so a failed canary never leaves us planless.
- **Fail closed, not open:** absent role-state on a **known team workspace** (cwd in a team
  worktree / team label) → **block + alarm**, not default-allow. A genuinely non-team
  workspace still allows (so Eric's own sessions are untouched).
- **Robust plan-path resolution** for `qa/SCENARIOS.md` (don't silently miss it).
- **Format check can't false-pass on malformed** — e.g. must not match category headers
  that appear inside fenced code blocks.
- **Liveness canary in the live smoke, per deploy** — prove the gate blocks/allows for real.

## 8 · Anti-gaming (recap)
- **Frozen plan** → can't shrink post-hoc to pass reconciliation.
- **State not latched** → can't flip-to-VERIFY then delete the plan.
- **Oracle independent of the SUT** → can't pass on the system's own say-so.
- **Severity frozen** → read from the frozen snapshot, not the working copy; can't be
  downgraded after the fact.
- Count / divergence rules are **honor-dressed** — backstopped only by reconciliation +
  the completeness review, not pretended to be machine-proof.

**Threat model (honest):** defends against *momentum* (skipping/stopping-short), not a
*malicious* agent with skip-perms (which could `rm` the hook's state dir — out of scope).

## Wiring (spawn-path change — gets a live smoke)
1. **Stamp role-state at spawn** — `roster.ensure_team` writes `~/.local/state/agent-team/
   roles/<ws> = role`; `remove_team` deletes it. Cheap.
2. **Register the hook, scoped to members** — `claude --settings <file>` per member
   (confirm the flag); fallback repo `.claude/settings.json` (relies on fail-closed above).
3. **Staged** — QE scenarios rule only; other `team-guard` rules stay off.

## Verification plan
- Unit: `plan_valid`, `is_read_only`, state derivation, reconciliation diff.
- Acceptance (real herdr, no agents): role-state stamped at spawn, removed on teardown.
- **Live smoke (required):** skip-perms **canary** (hook fires); QE blocked on a mutation
  with no plan, allowed after a valid frozen plan; fail-closed on a stamp-missing team
  workspace; reconciliation flags an unrun `Sn`.
- **QE self-adversarial:** QE attacks its own gate (the bypasses it listed).

## Implementation plan (after review)
1. `plan_valid_and_frozen` + `is_read_only` + plan-freeze + reconciliation + fail-closed in
   `bin/team-guard` (qe case), staged on.
2. Role-state stamp in `roster`/`startup`; cleanup in `remove_team`.
3. Hook registration scoped to members (confirm `--settings`); **skip-perms canary first.**
4. Adopt `qa/SCENARIOS.template.md` as the **version-controlled canonical** (home in the
   repo, e.g. `roles/`) and have `ensure_team` **copy it into each QE's `qa/` at spawn**
   (like `qa/CLAUDE.md`) — it must not live only in a throwaway `qa/`. Keep the template +
   `roles/qe.md` + this spec in lockstep on the **RESULTS-block layout** (plan rows frozen;
   results in the separate RESULTS block; reconcile against the frozen snapshot).
5. Rewrite the dev→QE handoff in `roles/developer.md` + `roles/pm.md` (the six handoff items;
   examples WITH results as floor-not-scope; sharpened oracle; flag unobservable claims).
6. Tests (unit + acceptance), live smoke + canary, QE self-adversarial pass, completeness-review step.
7. Changelog + fold into `docs/teams-spec.md`.

## Open decisions for Eric
- **D0** Gating risk #1 (hooks under skip-perms) is **retired by POC** — no decision, just noted.
- **D1** Activate the dormant hook infra now (stamp role-state at spawn + register hook),
  **staged to this gate only?**
- **D2** Confirm the **read/mutate split** over a command counter.
- **D3** Severity: **3 vs 4 levels** (P0–P3 proposed).
- **D4** **Who runs the completeness review** (Eric / second agent).
- **D5** Final category list; scope (teams only, or also the deferred standing QE).
- **D6** The review-token integrity dependency (§6): does staging include the `qe`
  **write-boundary** rule (needed so QE can't forge its own sign-off), or only the
  scenarios rule?

## Appendix — a worked handoff (team-layout feature)
Not a pass/fail script; floor + what QE needs to hunt above it.

> **Interface.** From `/Users/eric/projects/agent-team`: `team-dev-qe [tier] [--name <id>]`
> creates a dev+qe team; `team-ls`; `team-rm <teamkey>`. teamkey = `dq` / `dq-<id>`.
>
> **Expected situations + results (floor — ALL I know):**
> - `team-dev-qe --name foo` → 3 linked worktrees `worktrees/dq-foo{,-qe,-review}` on
>   `ag/dq-foo{,-qe,-review}`, 3 lines `AG_dq-foo{,_qe,_review}`, one agent each; QE cwd ends `/qa`.
> - commit in the dev worktree → reviewer worktree sees it via git, no push; uncommitted does not.
> - run again, same name → no-op, still those 3.
> - `team-rm dq-foo` → all 3 worktrees, lines, and branches gone.
>
> **Invariants.** git status stays clean; agent names globally unique; teardown leaves zero residue.
> **Risk surface.** mutates shared git state; spawn timing; prefix namespace; past bug = lingering branches.
> **Oracle per claim.** worktrees → `git -C <repo> worktree list` (not stdout), discriminates count+paths;
> isolation → `git -C <review-wt> log <devbranch>` *(HAZARD: combination)*; residue → sweep worktree-list +
> `git branch --list 'ag/dq-foo*'` + `ls worktrees/`; QE cwd → `herdr agent list` cwd field; spawn readiness
> *(HAZARD: timing)*.
> **Safe env.** throwaway `--name`; scratch repo in `/tmp` for destructive cases; bash+git+herdr suffice.
> **Not given:** the implementation, or these framed as the scope.

QE carries the floor in, then **adds** (black-box): name collision with a live team, a
`--name` with a slash, partial teardown (one member worktree removed by hand), two teams
racing the same name, a prefix-colliding repo, … — union = the plan.

## Appendix B — `roles/qe.md` text (QE-authored; apply at BUILD, not now)
Staged here so spec + template + role agree on paper. **Not** yet written into the live
`roles/qe.md` — it describes a gate that doesn't exist, so applying it now would mislead a
spawned QE. Applied in implementation step 5.

> ## The plan file and the gate
> Your plan is `qa/SCENARIOS.md`, in two parts that never mix:
> - **`Sn` DEFINITIONS**, one per line: `id | action | expected observable | oracle | severity`.
>   When the plan first becomes well-formed the gate snapshots these lines OUTSIDE `qa/`; that
>   snapshot is authoritative. Severity is set here once and read only from the snapshot
>   thereafter — you cannot downgrade it later.
> - **RESULTS block**, filled during VERIFY: `id | PASS|FAIL|WARN|SKIP(reason) | evidence`.
>   Results never touch definition lines and never restate severity.
> At the end the gate reconciles your RESULTS `Sn`-set against the FROZEN `Sn`-set: every
> frozen `Sn` must have a result (no silent drop); none added/removed after freeze (no shrink).
> Verdict = highest-severity FAIL, read from the frozen copy.

## Confidence
- Enforces plan-exists + plan-fully-run, meters state-change: **high** (artifact-grounded).
- Prevents the exact failures (skipped planning; stopped at the floor): **high.**
- Raises plan quality: **moderate–good** — solid floor + required adds + sharpened oracle +
  reconciliation + completeness review; the review is the real quality layer, not the hook.
- Wiring lands without regressions: **medium** until the live smoke. The biggest unknown —
  do hooks fire/block under skip-perms — is now **POC-verified yes**, so the approach is
  sound; remaining risk is the spawn-path seam (stamp + registration), historically bug-prone.

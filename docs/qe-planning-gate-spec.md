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
Six things. The first is the floor QE starts from; the rest aim and equip its hunt.

1. **Known cases, with their expected results.** Concrete pairs: "this input → you should
   see this." Hand over *every* known case. This is the floor QE builds on, not the limit of
   what it tests. (More is better. The old mistake wasn't giving these — it was treating them
   as the whole job.)

2. **Interface.** How the feature is called: inputs and outputs.

3. **Invariants — what must always stay true.** For example: git status stays clean, agent
   names are unique, teardown leaves nothing behind. QE uses these to invent attacks; it
   doesn't re-derive them.

4. **Risk surface — what the feature touches and where it's shaky.** For example: changes
   shared git state, depends on spawn timing, shares the 2-letter prefix namespace. This
   points QE's hunt. It is *not* how the feature was built.

5. **For each claim, an oracle — a specific way to check it from the outside.** Each one must:
   - not trust the system's own say-so — check git / the filesystem / herdr directly, not the
     command's own output;
   - not be destructive, or come with a cleanup check;
   - actually tell right from wrong, not just "something happened."

   Flag any check that only works by combining steps, or only holds for a moment (timing). If
   a claim has *no* outside check at all, say so up front — that's a spec defect. If the only
   check is a risky one: for a low-severity claim, warn and move on; for a merge-blocker, stop
   (or get the dev to supply a safe check) — don't ship something important you can't verify.

6. **A safe place to run, plus any tools.** A sandbox and the go-ahead for the dangerous
   cases (running things at once, half-finished teardown, colliding with a live team), and any
   tool plain bash can't reach.

**Not handed over:** the implementation, and the known cases dressed up as "the complete test list."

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
| **EXPLORE** | no valid frozen plan | **reads** (allowlist) + alignment messaging | **any mutation** |
| **VERIFY** | `SCENARIOS.md` shape-valid + frozen | everything — run the plan | — |

- **Transition (one step, v1):** `SCENARIOS.md` becomes shape-valid → the hook **freezes** it
  (snapshot/hash into its **own state dir, outside `qa/`**) → VERIFY. No reviewer token in the
  required path — the completeness review is a **Future enhancement** (Eric's v1 call).
- **Read/mutate gate** (replaces the scrapped budget — it meters *state change*, the real
  danger, not command count): EXPLORE allows an allowlist of read-only commands (`ls`,
  `cat`, `grep`, `find`, `git log/status/diff/show`, `herdr … list/get`); anything
  unclassifiable is treated as a **mutation** and blocked (**fails safe**). Gives "poke
  before planning" as read-only inspection; running happens in VERIFY.

```sh
# Fires only for a QE workspace (role-state). See "Silent-soft defenses" for fail-closed.
echo "$CMD" | grep -qE '^herdr agent (prompt|read) ' && exit 0   # alignment messaging
frozen_plan_ok && exit 0                                         # VERIFY: mutations allowed
is_read_only "$CMD" && exit 0                                    # EXPLORE: reads allowed
block "no mutations before a frozen plan — write qa/SCENARIOS.md (reads are fine)"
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
frozen hash) **from an approver other than the QE** (Eric or a teammate); an unapproved P0/P1
`SKIP` reconciles as **FAIL**. P2/P3 may `SKIP` with a logged reason. SKIP is an approved
exception, never a self-serve checkbox. (This is a reconciliation-time check, not a transition
gate — and it's why the unforgeable-token infra, **D6**, stays even though the review is deferred.)

## 5 · Severity → consequence
- **P0** blocks merge / hard-stop / escalate · **P1** blocks ship · **P2** tracked,
  non-blocking · **P3** logged.
- The **highest-severity FAIL sets the gate.** Severity = **consequence** (not who authored
  the case), **assigned at plan time and frozen** with the plan.
- **[D]** 4 levels (P0–P3) vs 3.

## 6 · v1 residual risk — plan QUALITY is not gated (accept knowingly)
v1 enforces **existence + execution + no-severity-downgrade + no-skip-on-hard-cases**. It
does **not** enforce plan *quality*: a shallow-but-shape-valid plan still passes. That is the
explicit tradeoff of deferring the completeness review (below) — Eric's v1 call. The quality
backstops that remain are the handoff (a solid floor + risk surface + oracle) and a human
glance at `SCENARIOS.md` whenever one happens. Flagged so it's signed off knowingly.

**Where the weight moved with the review gone (QE's note):**
- The **shape-check is now the sole automated transition gate.** It catches empty/omitted
  (missing category, empty feature-specific box, malformed `Sn`) but not junk-but-shaped —
  the residual above. So its correctness is load-bearing: the grep must not false-pass (e.g.
  headers inside code fences) — see §7.
- **SKIP-approval is the only human-in-the-loop in v1, and only on the SKIP path.** A QE that
  marks everything PASS/FAIL never touches a human. Consistent with the mechanical-v1 choice —
  flagged so the narrowness of the human touchpoint is explicit.

## 7 · Silent-soft defenses (the gate failing to fire, undetected)
- **Skip-perms behavior — POC-VERIFIED 2026-12-20 (gating risk #1 retired).** A minimal
  PreToolUse hook was run against headless `claude --dangerously-skip-permissions`: it both
  **fired** (stdin showed `"permission_mode":"bypassPermissions"`) **and blocked** a tool
  call (`exit 2` → the model reported *"The command was blocked by a PreToolUse hook"*). So
  the enforcement model holds under skip-perms. **Scope (QE's catch):** the POC proved the
  **enforcement primitive** (hook fires + blocks, headless). It did **not** prove the gate's
  **decision logic** (resolve the qe role, find `qa/`, read plan state, compare the frozen
  hash, check SKIP tokens), nor that it works in a **herdr pane** (team members run in panes,
  not headless). Those are still build + test. So the **per-deploy liveness canary must run in
  the real herdr-pane spawn context**, not just headless. *Plan B if it ever regresses:* run
  the QE **without** skip-perms behind a pre-approved read allowlist (hook still gates
  mutations) — documented so a failed canary never leaves us planless.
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
- Count / divergence rules are **honor-dressed** — in v1 backstopped only by reconciliation
  (+ a human glance); the completeness review that would really backstop quality is deferred.

**Threat model (honest):** defends against *momentum* (skipping/stopping-short), not a
*malicious* agent with skip-perms (which could `rm` the hook's state dir — out of scope).

## Future enhancements (not v1 — Eric deferred the review)
- **Completeness review, token-gated.** A reviewer (human or second agent) checks
  `SCENARIOS.md` for real hunting, a real feature-specific box, **and severity sanity** (an
  easy-pass QE rates everything P3). Enforced as a **two-step transition** — shape-valid ⇒
  freeze (read-only, awaiting review) ⇒ reviewer **approval token** (outside `qa/`, bound to
  the frozen hash, QE can't forge it) ⇒ VERIFY. This is where QE's [HIGH] review-token gap
  lives; it only matters once a review exists. (The unforgeable-token infra it needs is
  already pulled into v1 by the SKIP-approval token — see D6.)
- Closes the v1 residual (§6): plan *quality*, not just existence/execution.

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
6. Tests (unit + acceptance), **live smoke + canary in a real herdr pane**, QE self-adversarial
   pass. (Completeness-review step is deferred — Future enhancements.)
7. Changelog + fold into `docs/teams-spec.md`.

## Open decisions for Eric
- **D0** Gating risk #1 (hooks under skip-perms) — **primitive retired by POC**; the gate's
  decision logic + herdr-pane context still need the build-time live smoke. FYI, no decision.
- **D1** Activate the dormant hook infra now (stamp role-state at spawn + register hook),
  **staged to this gate only?**
- **D2** Confirm the **read/mutate split** over a command counter.
- **D3** Severity: **3 vs 4 levels** (P0–P3 proposed).
- **D5** Final category list; scope (teams only, or also the deferred standing QE).
- **D6** The unforgeable-token integrity dependency: the **SKIP-approval token** (§4) needs
  the QE unable to write outside `qa/`. Does staging include the `qe` **write-boundary** rule,
  or only the scenarios rule? (Was also needed by the review — now deferred — but D6 stays,
  justified by SKIP-approval.)
- *(D4 "who runs the completeness review" is deferred with the review — see Future enhancements.)*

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
- Raises plan quality: **moderate (v1)** — solid floor + required adds + sharpened oracle +
  reconciliation + no-skip-on-hard-cases lift it, but the real quality layer (the completeness
  review) is deferred, so a shallow-but-valid plan still passes. Closed when review lands.
- Wiring lands without regressions: **medium** until the live smoke. The biggest unknown —
  do hooks fire/block under skip-perms — is now **POC-verified yes**, so the approach is
  sound; remaining risk is the spawn-path seam (stamp + registration), historically bug-prone.

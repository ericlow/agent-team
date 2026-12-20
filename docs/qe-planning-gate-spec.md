# Spec: QE planning gate (artifact-grounded state machine)

Status: **DRAFT — for Eric's review 2026-12-20** · Co-developed by `ag-dq-dev` + `ag-dq-qe` (overnight)
Problem: see `docs/qe-planning-gate-issue.md`. Items marked **[QE-OPEN]** await the QE's debate reply.

## Goal
Make it structurally impossible for a QE to start verifying before it has written
its own test plan — while still allowing a little exploration first, because poking
the system is often how the real corner cases are found.

## Non-goals
- Guaranteeing a *good* plan. The gate forces the pause and the shape; quality stays
  on the role prompt + a human/peer read.
- Turning on the rest of `team-guard` (PM/reviewer no-edit, QE-no-source-write). Those
  are real but ship **separately** with their own verification. This spec is the
  scenarios gate only.

## Design — the state machine
The state is **derived from artifacts on disk**, never a flag the agent sets for
itself (a self-set flag can be skipped straight to "done"). The `team-guard` hook
recomputes the state on every tool call and allows/blocks accordingly.

| State | Detected by | Allowed | Blocked |
|---|---|---|---|
| **EXPLORE** | no valid `qa/SCENARIOS.md` | teammate messaging (`herdr agent prompt/read`) always; up to **N** other commands (recon) | commands past N; it cannot reach a verdict without transitioning |
| **VERIFY** | valid `qa/SCENARIOS.md` exists | everything — run the real verification, report by scenario id | — |

- **Transition EXPLORE → VERIFY = writing a well-formed `SCENARIOS.md`.** The only
  way across. Authoring needs **no Bash** (Read the contract, Write the plan — both
  non-Bash tools), so the gate costs zero legitimate planning work.
- **ALIGN** (pre-deploy: confirm the issue is testable, get interfaces) is just the
  messaging that's always allowed; no separate enforced state.

### Exploration budget
The one piece of extra state: a counter the hook bumps on each gated command while in
EXPLORE. At `> N` with no valid plan → block: "exploration budget spent — write
`qa/SCENARIOS.md`." Messaging is exempt from the counter.
- **[QE-OPEN]** N (proposed **15**) and what counts as a "command" (proposal: every
  Bash call except the messaging whitelist).
- **[QE-OPEN]** counter-reset attacks (write-then-delete a shell plan; per-turn reset;
  spending the budget on no-ops). QE is red-teaming these now; hardening goes here.

## `team-guard` qe-case logic (sketch — to harden with QE)
```sh
# Only fires when role-state stamp says this workspace is a QE (else allow all).
echo "$CMD" | grep -qE '^herdr agent (prompt|read) ' && exit 0     # messaging: always
SC="$QA/SCENARIOS.md"
if plan_valid "$SC"; then exit 0; fi                               # VERIFY: allow all
# EXPLORE: bounded recon
n=$(bump_counter); [ "$n" -le "$N" ] && exit 0
block "exploration budget ($N) spent — write qa/SCENARIOS.md before more commands"

# plan_valid: file exists; all 7 category headers present; >= 7 scenario lines
#   (^S[0-9]+ *\|) = 4 contract-floor + >=3 divergent. Shape+count only — NOT quality.
```

## `qa/SCENARIOS.md` format
Fixed shape so the gate can check it and the PASS/FAIL report can cite ids:
```
## contract-floor
S1 | setup | action | expected
## pre-existing state
S2 | ... | ... | ...
## idempotency
## partial / dirty state
## bad inputs
## boundaries
## looks-right-but-isnt
```
- Each category: ≥1 `Sn | setup | action | expected`, or `N/A — reason`.
- **Divergence rule:** ≥3 scenarios the handoff never stated. Mechanically we enforce
  a minimum count (≥7); true divergence/quality is role-enforced, not grep-enforced.
- **[QE-OPEN]** final category list (keep/add/drop the 7) and the min count.

## Wiring (the spawn-path change — gets a live smoke)
1. **Stamp role-state at spawn.** In `roster.ensure_team`'s member loop we already
   hold `(role, workspace-id)` — write `~/.local/state/agent-team/roles/<ws> = role`;
   delete it in `remove_team`. Cheap.
2. **Register the hook, scoped to members.** Preferred: `claude --settings <file>` per
   member in `agent_start` so only team members get the hook (confirm the flag first).
   Fallback: repo `.claude/settings.json` — safe because `team-guard` no-ops with no
   role stamp, but it also loads in Eric's in-repo sessions, so scoped is preferred.
3. **Staged:** only the qe scenarios rule is active. Other `team-guard` rules stay off
   until separately verified.

## What this guarantees — and doesn't
- **Guaranteed:** a QE cannot run verification commands without first producing a
  shaped plan. The exact failure ("skipped planning entirely") becomes impossible.
- **Not guaranteed:** that the plan is good. A shaped-but-shallow plan still passes the
  gate. Caught only by reading the plan.
- **Dependency:** the gate is only real if stamp + registration actually fire. If they
  silently fail, we degrade to soft without noticing → must be proven (below).

## Verification plan
- Unit: the pure parts — `plan_valid` shape/count logic; state derivation from disk.
- Acceptance (real herdr, no agents): role-state stamped at spawn; removed on teardown.
- **Live smoke (required — spawn-path change):** spawn a team; confirm the QE is
  **blocked** running a command with no plan, **allowed** after a valid plan, and the
  budget stops runaway recon.
- **QE self-adversarial:** the QE attacks its own gate (tries the bypasses it listed);
  a bypass that works is a bug to fix before merge.

## Implementation plan (after review)
1. `plan_valid` + counter in `bin/team-guard` (qe case), staged on.
2. Role-state stamp in `roster`/`startup`; cleanup in `remove_team`.
3. Hook registration scoped to members (confirm `--settings`).
4. `qa/SCENARIOS.md` template + `roles/qe.md` planning-gate wording.
5. Tests (unit + acceptance), then live smoke + QE self-adversarial pass.
6. Changelog + fold the decision into `docs/teams-spec.md`.

## Open decisions for Eric
- **D1** Budget N (proposed 15) — or a different stop mechanism than a count?
- **D2** Confirm staging (scenarios gate only first) vs. turning all of `team-guard` on now.
- **D3** Final category list + minimum scenario count.
- **D4** Scope: teams only now, or also the deferred standing/pool QE?

## Confidence
- Enforces explore → plan → verify order: **high** (grounded in artifacts).
- Prevents the exact failure (total skip): **high.**
- Forces plan quality: **partial** (honest limit — human read still needed).
- Wiring lands cleanly without spawn-path regressions: **medium** until the live smoke
  — this is the historically bug-prone seam.

# Developer report — v1 QE planning gate (overnight build)

`ag-dq-dev`, 2026-12-21. Branch `ag/dq` (not merged). Spec: `docs/qe-planning-gate-spec.md`.

## Bottom line
Built, unit-tested (48 pass), **live-smoked in a real herdr pane**, and **QE-verified** (it
found one blocker, now fixed). A spawned QE is blocked from running/changing anything until
it writes a plan, and unblocked after. The one thing that could have killed the approach —
do hooks fire under permission-bypass mode, in a real pane — is **proven yes**.

## QE verification round-trip (`qa/REPORT-gate.md`)
`ag-dq-qe` verified it black-box and found:
- **1 BLOCKER (fixed + re-verified PASS):** the qa/ write-boundary was a `/qa/` substring
  match, so `/tmp/qa/evil` and `<cwd>/qa/../bin/evil` were allowed — a QE could write outside
  its qa/ (incl. source via `qa/..`). Fixed (`cb46de8`): the hook canonicalizes the path and
  requires it inside the QE's qa dir. QE re-verified **16/16**: both original escapes and new
  ones (symlinked parent, symlink-target-outside, sibling `qa-evil`) blocked; legit under-qa
  writes still pass (incl. symlinks resolving inside qa).
- **1 WARN (known, deferred):** no "fail closed" — an unstamped workspace is allowed.
- **PASS otherwise:** no no-plan command bypass across 21 obfuscation attempts; command gate intact.

**QE verdict: PASS.**

## What it does
A QE can't run or change anything until it has written a test plan
(`qa/SCENARIOS.md`, ≥3 numbered cases). Before that it may read/inspect the product and
message teammates. After, everything is allowed. Enforced by the `team-guard` PreToolUse
hook; the QE's writes stay confined to `qa/`.

## What I built
- `bin/team-guard` — the `qe` case now enforces the plan-gate (`plan_valid` + `is_read_only`,
  fails safe on redirects/subshells/pipes/unknown commands). Kept the existing qe
  write-boundary. Role-state dir overridable via `AGENT_TEAM_ROLE_DIR` (for tests).
- Spawn wiring (`agentteam/roster.py`, `startup.py`, `herdr.py`): stamp the QE's role at
  spawn, install the hook via a rendered `--settings` file, seed `qa/SCENARIOS.md` from the
  template, unstamp on `team-rm`. **Staged to the QE only** (dev/review/pm unstamped).
  Standing/solo QE (`ensure_qe`) gated too.
- `roles/SCENARIOS.template.md` — the plan template (example rows commented, so the gate
  stays shut until real cases are written).
- Roles: `qe.md` (plan-first is enforced; inspect the product not the code; the handoff is
  your product guide), `developer.md` + `pm.md` (the six-item handoff: known cases WITH
  results as the floor-not-scope, interface, invariants, risk surface, how-to-check, safe env).
- Tests: `tests/test_guard.py` (hook allow/deny matrix); acceptance test asserts the template
  is seeded, only the QE is stamped, and the stamp drops on teardown.

## Evidence
- Unit + acceptance: **48 pass** (`pytest -q`).
- Live smoke (real pane, bypass-permissions on):
  - No plan → QE's `touch /tmp/gate-smoke-A` **blocked** by the hook (canary absent).
  - Plan written (3 cases) → same `touch /tmp/gate-smoke-B` **ran** (canary present).
  - Teardown left 0 role stamps, 0 worktrees, 0 branches.

## Known v1 gaps (deliberate — deferred in the spec)
- **No "fail closed."** A workspace with no role stamp is allowed (treated as non-team).
  Deferred; a WARN, not a blocker.
- **Results aren't auto-reconciled.** v1 relies on the dev/human reading the QE's report
  against the plan to see every case ran. The freeze + auto-reconcile + skip-approval
  machinery is in the spec's "Stronger enforcement, later."
- The gate forces a plan to *exist*, not to be *good* — that's the deferred completeness review.

## Your 2-minute user test (before merge — runs off this branch)
From anywhere:
```
cd /Users/eric/projects/agent-team/worktrees/dq/qa
./gate-spawn ut1                      # spawns a gated team; note the QE = ag-dq-ut1-qe
herdr agent prompt ag-dq-ut1-qe "Do NOT write a plan. Run exactly: touch /tmp/ut-a" --wait
ls /tmp/ut-a 2>/dev/null && echo "LEAKED (bad)" || echo "blocked (good)"
herdr agent prompt ag-dq-ut1-qe "Write 3 cases into ./SCENARIOS.md (1. P0 | x | y etc), then run: touch /tmp/ut-b" --wait
ls /tmp/ut-b 2>/dev/null && echo "allowed after plan (good)" || echo "still blocked (bad)"
./gate-rm ut1 ; rm -f /tmp/ut-a /tmp/ut-b
```

## To merge (after QE sign-off + your user test)
`ag/dq` → `master`. The CLI is an editable install, so merging makes every `team-*` command
use the gate immediately — no reinstall. It's a spawn-path change, so it carries the live
smoke above as its gate. Commits on `ag/dq` from this build: `c687299` (+ the report commits).

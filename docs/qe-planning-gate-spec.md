# Spec: QE planning gate (artifact-grounded state machine)

Status: **DRAFT — for Eric's review 2026-12-20** · Co-developed by `ag-dq-dev` + `ag-dq-qe` (overnight)
Problem: see `docs/qe-planning-gate-issue.md`. Items marked **[QE-OPEN]** await the QE's debate reply.

## Goal — two independent levers
1. **Force a plan to exist** (the *gate*): make it structurally impossible to start
   verifying before writing a test plan — while still allowing a little exploration
   first, because poking is how real corner cases surface.
2. **Make a good plan possible** (the *handoff contract*): change what the dev hands
   QE so adversarial planning can even happen — interface + invariants + risk surface
   + oracle, **not** a pass/fail checklist.

The gate without the handoff just forces a plan built from the dev's checklist — which
is exactly what made QE lazy. **QE's finding: the handoff is the bigger lever.** Both
ship together.

## Non-goals
- Guaranteeing a *good* plan outright. Three layers raise the ceiling: the **handoff
  contract** makes good planning possible, the **gate** forces a plan to exist, a
  **human/peer read** is the final quality check. No layer alone guarantees quality.
- Turning on the rest of `team-guard` (PM/reviewer no-edit, QE-no-source-write). Those
  are real but ship **separately** with their own verification. This spec is the
  scenarios gate only.

## What the dev gives QE — the handoff contract (the biggest quality lever)
The gate forces a plan to exist; the dev's **inputs** decide whether the plan can be
good. The last failure started here: a polished E1–E4 pass/fail checklist handed QE a
ready script, so it ran the script instead of hunting. (QE's finding.)

**The dev gives QE, in the issue/contract:**
1. **Interface** — call shape, inputs, outputs. The edge of the black box.
2. **Invariants** — what must stay true, as *properties* not steps: "git status stays
   clean", "agent names globally unique", "teardown leaves no residue". Invariants are
   **generative** (they make QE ask *how do these break?*); a checklist is **terminal**
   (it makes QE confirm). Single biggest lever.
3. **Risk surface** — what the feature *touches* and what's fragile/uncertain: "mutates
   shared git state", "depends on spawn timing", "lives in the prefix namespace". Aims
   QE's hunt. This is a risk hint, **not** how it was built — method kills independence.
4. **Oracle per claimed behavior** — for every behavior the dev claims, how QE can
   observe it **externally** (git/herdr/DB/fs) without reading source. A behavior with
   no external observable is untestable by construction → **the dev flags it as a spec
   defect up front**, not something QE discovers later.
5. **Safe env + clearance + tools** — a sandbox and go-ahead for the dangerous
   scenarios (concurrency, partial teardown, collision with a live team) and any
   black-box tool standard bash can't reach. *QE won't plan what it can't safely run —
   capability bounds imagination.*

**The dev does NOT give:** a pass/fail checklist of expected results, or the implementation.

**Boundary refinement (dev ↔ QE):** withholding *expected results* is not withholding
the *intended behavior*. The dev still states what the feature should do — as **claims
paired with an oracle** (#4) and as **invariants** (#2) — so QE knows what to attack. It
just isn't pre-packaged as "run X, expect Y." Claims + oracle + invariants + interface +
risk → QE derives its own scenarios, including the adversarial ones the dev never listed.

This reshapes `SCENARIOS.md`: the first category is not "copy the dev's checklist" — it
is **invariant-floor** (one scenario per invariant on the golden path, derived by QE);
the other six hunt for how the invariants and risk surface break.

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
## invariant-floor         (one scenario per stated invariant, on the golden path)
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
- `invariant-floor` is derived by QE *from the dev's invariants*, NOT copied from a dev
  checklist (there is no checklist — see the handoff contract above).
- **Divergence rule:** ≥3 scenarios the handoff never stated. Mechanically we enforce a
  minimum count (≥7); true divergence/quality is role-enforced, not grep-enforced.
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
5. **Rewrite the dev→QE handoff contract in BOTH role files** — the current contract is
   "populate the issue with expectations", i.e. the checklist that made QE lazy:
   - `roles/developer.md` ("Working with QE" / "QE Handoff Contract"): give interface +
     invariants + risk surface + oracle + safe env; **no pass/fail checklist**; flag any
     behavior without an observable oracle as a spec defect.
   - `roles/qe.md`: the issue is **input to** your scenario set — derive scenarios from
     invariants/risk, never run a handed checklist; if a claim has no oracle, `[BLOCKED]:
     unobservable claim` (a spec defect), not a guess.
6. Tests (unit + acceptance), then live smoke + QE self-adversarial pass.
7. Changelog + fold both decisions (gate + handoff) into `docs/teams-spec.md`.

## Open decisions for Eric
- **D1** Budget N (proposed 15) — or a different stop mechanism than a count?
- **D2** Confirm staging (scenarios gate only first) vs. turning all of `team-guard` on now.
- **D3** Final category list + minimum scenario count.
- **D4** Scope: teams only now, or also the deferred standing/pool QE?
- **D5** Adopt the handoff-contract redesign (interface + invariants + risk + oracle,
  **no checklist**) and the oracle-defect gate (unobservable claim → spec defect)? This
  rewrites the dev→QE contract in both role files and is, per QE, the bigger quality lever.

## Confidence
- Enforces explore → plan → verify order: **high** (grounded in artifacts).
- Prevents the exact failure (total skip): **high.**
- Raises plan quality: **moderate** — the handoff contract (invariants not checklist,
  guaranteed oracle) makes good planning possible, which is a real lift; the gate can't
  force it and a human read is still the final check.
- Wiring lands cleanly without spawn-path regressions: **medium** until the live smoke
  — this is the historically bug-prone seam.

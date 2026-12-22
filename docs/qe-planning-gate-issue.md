# Issue: QE skipped its own planning phase and ran only the dev's handoff

Status: **open** · Found 2026-12-19 · Co-authored by `ag-dq-dev` (dev) + `ag-dq-qe` (QE)
Fix design: see `docs/qe-planning-gate-spec.md`.

## What happened
Verifying the team-layout feature, the QE ran the dev-supplied expectations
(E1–E4) and stopped. It derived **no independent scenarios** — no bad inputs, no
partial/dirty teardown, no name collisions, no boundaries. It did catch a real
blocker (QE-cwd), but only because the contract happened to assert it. The classes
of failure the contract did *not* list were never tested.

## Why that matters
The handoff describes the known/happy paths. The entire value of an adversarial QE
is the cases the **dev didn't think to list**. If QE's scope is the handoff, QE is
checking the dev's homework, not attacking the feature — and it stops being
adversarial.

## Root cause (QE's own diagnosis)
> "I let your handoff set my test scope instead of treating it as input to my own
> scenario set. The instruction to plan was right there in roles/qe.md; I skipped
> it under momentum. So more/louder words won't fix it — we need a gate."

## Durable learnings
1. **Role instructions are soft.** An agent can skip a correct, present instruction
   under momentum — and did. Reliability needs a **harness-enforced gate**, not a
   louder prompt. (A hook the harness runs, vs. words the agent chooses to follow.)
2. **A handoff is INPUT to QE's scenario set, not its scope.** QE must derive cases
   the issue never mentioned.
3. **Exploration-first is good practice but needs a hard stop**, or it rationalizes
   into "just verifying" — which is exactly this failure.
4. **A gate can force the pause, not the quality.** It can make QE produce a plan;
   it can't make the plan good. Plan quality still needs a human/peer read.
5. **Enforcement must be proven to fire.** If the gate's wiring (role stamp + hook
   registration) silently breaks, we're back to soft without noticing — so the gate
   itself must be tested (incl. QE adversarially testing its own gate).
6. **The dev→QE handoff shape decides plan quality — but withholding is the wrong fix**
   (converged with Eric + QE). The failure was handing E1–E4 as the *scope*, not *having*
   them. The axis is **floor-vs-scope, not results-vs-behavior.** Final model: the dev (and
   PM) hand the expected situations **with expected results** (the floor and the
   "agreement" QE's own gate requires); QE **adds** the cases the dev missed — positive,
   negative, and corner — tested **black-box** through the interface, never reading source;
   the **union is the plan**; a **reconciliation gate** forces the whole plan to run. The
   oracle must be a *specific* observation: independent of the system's self-report,
   non-destructive (or residue-swept), and discriminating.

## Fix (summary)
An artifact-grounded **state machine** enforced by `team-guard`: `EXPLORE` (bounded
recon, messaging always allowed) → must write a well-formed `qa/SCENARIOS.md` →
`VERIFY` (full access, report by scenario id). Staged: this gate only, first. Full
design and open decisions in the spec.

# Validating a role change on fresh copies of the team itself

A note on how the QE role rules in this repo (the "standard of evidence" and the
"scope" rules) were arrived at — because the *method* turned out to be as useful as
the fixes.

## What we did

We changed the agent-team's own role prompts (`roles/qe.md`, `roles/developer.md`,
`roles/reviewer.md`) and, in the same working session, **tested each change by booting
fresh throwaway teams to validate a real pull request** (a scraper PR on another repo)
and watching whether the new rule actually changed what the agents did. The tool was
rewriting its own definition and running controlled experiments on new copies of itself
to see if the rewrite worked.

The install was pointed at the working branch, so every freshly-spawned team rendered
the edited roles. Each trial was a new team with a new name, given the identical task
with no hints on how to test.

## Why it worked

- **Measured, not asserted.** A change isn't "done" because the prompt reads better;
  it's done when fresh instances behave differently. We got a real before/after:
  the same task went from 0/3 teams doing the deep check to 3/3 after the fix.
- **Isolation makes the measurement honest.** Each trial was a brand-new team with no
  memory of the conversation. So a passing run is evidence about the *role*, not about
  the discussion that produced it. (Reusing a team that had already been coached would
  prove nothing.)
- **A population shows what one run can't.** Running several independent teams is what
  revealed the real cause: whether the QE checked the database didn't depend on the QE
  at all — it depended on how the *dev* scoped the contract. One trial looked like a QE
  problem; the spread across trials pointed at the dev side, which is where the fix went.
- **Judge by behavior, not by self-report.** The deciding read each time was the QE's
  own pane (what it actually ran), not the dev's summary of it. This is the same
  black-box discipline the role change itself was trying to instill — applied to the
  agents building that discipline.

## The recipe (reusable)

1. Make the role change on a branch; point the install at that branch so spawns render it.
2. Spawn N fresh teams (new names) on a real, representative task, with no hints.
3. Read each team's actual behavior directly (its pane / its outputs), not its summary.
4. Judge every run against one fixed, written pass criterion.
5. Compare against the pre-change baseline; if the change didn't move behavior, the
   prompt isn't the lever — look elsewhere (often upstream, e.g. the contract/scope).
6. Run trials sequentially when they share a live environment (DB, a channel), or they
   clobber each other and the results are worthless.

## Honest limits

- **Not autonomous insight.** A human stayed in the loop and kept poking holes (a count
  isn't proof; a tally is a count; a sample isn't the full set; scope was the real knob).
  The automation supplied the labor and the measurements; the pressure that produced the
  insight was human. Don't read this as the system improving itself unaided.
- **Expensive.** Each trial is a full team of agents; a handful of trials is many agents.
  Worth it for a change to shared infrastructure; overkill for a one-off.
- **Throwaway and contained.** Every test team was a disposable worktree on its own
  branch, torn down after. The real role changes stayed on feature branches pending
  review — the experiment's blast radius was the throwaway teams, nothing shipped.

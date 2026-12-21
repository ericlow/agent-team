# Spec: QE planning gate

Status: DRAFT — for Eric's review, 2026-12-21. Written by `ag-dq-dev` + `ag-dq-qe`.
Problem and learnings: see `docs/qe-planning-gate-issue.md`.
Simplified from the overnight draft per Eric's review (`qe-planning-gate-review-notes.md`):
terms defined where used, the plan artifact cut down, results reported through normal
channels, and the tamper-proofing moved to "Stronger enforcement, later."

## Goal — two parts, both in v1
1. **The gate.** A QE can't start testing until it has written a test plan.
2. **The handoff.** What the dev (and PM) give the QE decides whether that plan can be any
   good.

The handoff matters more — a gate on a thin plan buys little — but neither works alone.

## 1 · Handoff — what the dev (and PM) give QE
Six things. The first is the floor QE starts from; the rest aim and equip its hunt.

1. **The known cases, with their expected results.** Concrete pairs: "this input → you
   should see this." Hand over *every* known case. This is the floor QE builds on, not the
   limit of what it tests. (More is better. The old mistake wasn't giving these — it was
   treating them as the whole job.)
2. **Interface.** How the feature is called: inputs and outputs. Plus any documented test
   tools QE should use.
3. **Invariants — what must always stay true.** For example: git status stays clean, agent
   names are unique, teardown leaves nothing behind. QE uses these to invent attacks.
4. **Risk surface — what the feature touches and where it's shaky.** For example: changes
   shared git state, depends on spawn timing, shares the 2-letter prefix namespace. This
   points QE's hunt. It is *not* how the feature was built.
5. **How to check each claim from the outside.** For every behavior the dev claims, a
   specific check that: looks at git / the filesystem / herdr (or the test tool) directly,
   not the command's own output; isn't destructive, or comes with a cleanup; and actually
   tells right from wrong, not just "something happened." If a claim can't be checked from
   the outside at all, the dev says so up front — that's a spec defect.
6. **A safe place to run, plus any tools.** A sandbox and the go-ahead for the dangerous
   cases (running things at once, half-finished teardown, colliding with a live team).

**Not handed over:** the implementation, and the known cases dressed up as "the complete
test list."

## 2 · Planning — what QE does
- A task arriving means: write the plan first. The handoff is input, not the limit of what
  you test.
- **QE tests the black box — through the interface, or through the documented test tools —
  never by reading the source.**
- The plan is the dev's handed cases *plus* the cases QE adds: valid paths the dev didn't
  list, bad inputs, edge cases, half-finished / cleanup states, and at least one failure
  specific to *this* feature.

The plan is a numbered list of test cases in `qa/SCENARIOS.md`. Each case has three parts:
- **severity** — how bad it is if this case fails (3 levels):
  - **P0** blocks the merge · **P1** blocks the ship · **P2** tracked, doesn't block.
- **what you do** — the action.
- **what should happen** — the expected result, and how you check it from the outside.

### `qa/SCENARIOS.md` — format
```
# Test plan: <feature>
# each line: <n>. <severity> | <what you do> | <what should happen + how you check it>

1. P0 | run `team-dev-qe --name foo` | 3 worktrees exist — `git worktree list` shows dq-foo, dq-foo-qe, dq-foo-review
2. P1 | run it again, same name    | no-op; still exactly those 3 (same git worktree list)
3. P0 | team-rm dq-foo             | all 3 gone — no worktrees, branches, or sidebar lines left

# Must cover: the dev's known cases, bad inputs, edge cases, half-finished/cleanup
# states, and at least one failure mode specific to this feature.
```
The number is the case's id, so results can point back to it.

## 3 · The gate — write the plan before you can test
A small hook (`team-guard`) runs before every command a QE tries. One rule:

- **No plan file yet** → you may read, look around, and message teammates — but you may not
  run or change anything.
- **Plan file written** → everything unlocks. Go test.

It checks the files every time, so a QE can't just *say* it has planned — the plan has to
actually be there. Reading is allowed before planning (so you can poke around first);
running and changing things waits until the plan exists. The danger before planning is
*changing* state, not *looking* — ten reads are harmless, one `team-rm` is not.

```sh
# Runs only for a QE workspace (identified by a role-state file; see "Keeping it honest").
echo "$CMD" | grep -qE '^herdr agent (prompt|read) ' && exit 0   # message a teammate: always ok
plan_exists_and_valid && exit 0                                  # plan written: everything ok
is_read_only "$CMD" && exit 0                                    # no plan yet: reading ok
block "write qa/SCENARIOS.md before running or changing anything (reading is fine)"
```

Anything the hook can't classify as read-only is treated as a change and blocked — safer
to over-block. (Proven workable: a hook like this fires *and* blocks even under the
permission-bypass mode team agents run in — POC, 2026-12-20.)

## 4 · Results
QE reports results the normal way — to the dev, and/or on the Linear ticket — listing each
case number and its outcome (pass / fail / warn, or skip with a reason). No special block
inside the plan file.

The dev reads the report against the plan: **every case in the plan must have an outcome.**
A planned case with no result is the signal that QE stopped short. (This is a human check in
v1; "Stronger enforcement, later" makes it automatic and tamper-proof.)

The overall verdict is the worst failure: any P0 fail blocks the merge, any P1 fail blocks
the ship.

## Keeping the gate honest (so it doesn't fail silently)
- **It works under permission-bypass mode — proven.** The POC showed a PreToolUse hook both
  fires and blocks under `--dangerously-skip-permissions`. Still to prove at build time: the
  hook's real logic, and that it works inside a herdr pane (not just headless) — so the
  build includes a live check in a real pane. If it ever breaks, fall back to running the QE
  without bypass mode behind a read-only allowlist.
- **Fail closed.** If a workspace looks like a team member but has no role-state file, block
  and alarm — don't default to "allow." A normal non-team workspace still allows, so Eric's
  own sessions are untouched.
- **Don't be fooled by formatting** — the "is the plan valid" check must not be tricked by
  example lines inside a code block.

## Open decisions for Eric
- **D1** Turn the hook on now (stamp the QE's role at spawn + register the hook), for this
  gate only?
- **D2** Is "read-only is fine, changes are blocked until the plan exists" the right line
  (vs. some other limit)?
- **D3** ✅ Decided — **3 levels**: P0 blocks merge, P1 blocks ship, P2 tracked (non-blocking).
- **D5** Scope: teams only, or also the standing QE? And the final "must cover" list.

## Stronger enforcement, later (deferred from v1)
The overnight draft had more machinery to stop a QE from gaming its *own* plan. Deferred,
kept here so it's not lost. Add it if the human check in §4 proves too weak:
- **Freeze + auto-reconcile.** When the plan is first written, snapshot it outside `qa/`;
  at the end, automatically check the reported results cover every case in the snapshot — so
  the plan can't be quietly shrunk to look complete.
- **Skip needs a second person.** A P0/P1 case can't be marked "skipped" without approval
  from someone other than the QE.
- **Completeness review.** Before testing, a human or a second agent checks the plan is
  actually thorough (not just well-formed) and the severities are honest.

These need two things we'd add together: the QE can't write outside `qa/`, and an approval
token it can't forge. v1 does without them and relies on the dev reading the report.

## What v1 does and doesn't do
- **Does:** stop a QE from testing before it has a plan; make it test the black box; give it
  a real handoff to plan against; report every case's outcome to the dev.
- **Doesn't:** force the plan to be *thorough* (a thin-but-valid plan passes — the dev
  catches that by reading it), and doesn't yet stop a QE that games its own plan (see above).

## Wiring + build (after review)
1. Stamp the QE's role at spawn (`roster.ensure_team` writes a small role-state file;
   `remove_team` deletes it).
2. Register the hook for team members only; run the real-pane live check first.
3. The `team-guard` `qe` case: allow reads + teammate messages, block changes until
   `qa/SCENARIOS.md` exists and is valid; fail closed.
4. Ship a canonical `qa/SCENARIOS.md` template in the repo and copy it into each QE's `qa/`
   at spawn (the way `qa/CLAUDE.md` is).
5. Put the six handoff items into `roles/developer.md` and `roles/pm.md`; put the plan-first
   rule into `roles/qe.md`.
6. Tests + the real-pane live check; then have the QE try to get around its own gate.

## Appendix — a worked handoff (the team-layout feature)
What the dev hands QE — the floor, plus what QE needs to hunt above it. Not a finished test
list.

> **Interface.** From `/Users/eric/projects/agent-team`: `team-dev-qe [tier] [--name <id>]`
> creates a dev+qe team; `team-ls`; `team-rm <teamkey>`.
>
> **Known cases, with results (the floor):**
> - `team-dev-qe --name foo` → 3 worktrees `dq-foo{,-qe,-review}`, 3 sidebar lines, one
>   agent each; the QE agent's folder ends in `/qa`.
> - commit in the dev worktree → the reviewer worktree sees it via git, no push; an
>   uncommitted change does not.
> - run again, same name → no-op, still 3.
> - `team-rm dq-foo` → all 3 worktrees, lines, and branches gone.
>
> **Invariants.** git status stays clean; agent names are unique; teardown leaves nothing.
> **Risk surface.** changes shared git state; spawn timing; the shared prefix namespace; a
> past bug left branches behind.
> **How to check, from the outside.** worktrees → `git worktree list` (not the command's own
> output). residue → sweep `git worktree list` + `git branch --list 'ag/dq-foo*'` +
> `ls worktrees/`. QE's folder → the cwd field in `herdr agent list`.
> **Safe env.** a throwaway `--name`; a scratch repo in `/tmp` for destructive cases.
> **Not given.** the implementation.

QE then adds cases the dev didn't: a name collision with a live team, a `--name` with a
slash, a half-finished teardown, two teams racing the same name, a repo that shares the
prefix. The handed cases plus these are the plan.

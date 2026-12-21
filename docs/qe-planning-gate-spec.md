# Spec: QE planning gate

Status: DRAFT — for Eric's review, 2026-12-20. Written by `ag-dq-dev` + `ag-dq-qe`.
Problem and learnings: see `docs/qe-planning-gate-issue.md`. This spec replaces the
mid-debate detours listed under "Scrapped ideas."

## Goal — two parts, both built in v1
1. **The gate** — force the test plan to *exist* and *be fully run*. A QE can't start
   testing before it has written a plan, and can't call itself done while planned cases
   sit unrun.
2. **The handoff** — make a *good* plan possible. What the dev (and PM) hand the QE (§1)
   decides whether it can plan adversarially at all.

Of the two, the handoff matters more — a gate on a thin plan buys little — but neither
works alone, so both are in v1. (How the handoff works — the floor QE builds on and the
cases QE adds — is §1 and §2.)

## Scrapped ideas (do not bring these back)
Tried during the debate and dropped. Listed so they don't creep back.
- "Withhold the expected results / hand over no pass-fail list." Wrong. The dev and PM
  *do* hand over the known cases with their results — that is the agreement QE requires.
  (QE refuses to start, "no agreement," if there's no definition of correct output.)
- "QE re-derives the dev's cases, then diffs its own list against the dev's to find a
  gap." Dropped. The model is additive, not a cross-check.
- "A budget of N commands before planning." Replaced by the read/mutate gate (§3).

## Non-goals
- v1 does not guarantee a *good* plan by machine. A hook can force a plan to exist and be
  run; it can't force the plan to be thorough. See §6 and the deferred review.
- v1 does not turn on the rest of `team-guard`. That ships separately. This spec is the QE
  planning gate only.

## 1 · Handoff — what the dev (and PM) give QE
Six things. The first is the floor QE starts from; the rest aim and equip its hunt.

1. **Known cases, with their expected results.** Concrete pairs: "this input → you should
   see this." Hand over *every* known case. This is the floor QE builds on, not the limit
   of what it tests. (More is better. The old mistake wasn't giving these — it was treating
   them as the whole job.)
2. **Interface.** How the feature is called: inputs and outputs.
3. **Invariants — what must always stay true.** For example: git status stays clean, agent
   names are unique, teardown leaves nothing behind. QE uses these to invent attacks; it
   doesn't re-derive them.
4. **Risk surface — what the feature touches and where it's shaky.** For example: changes
   shared git state, depends on spawn timing, shares the 2-letter prefix namespace. This
   points QE's hunt. It is *not* how the feature was built.
5. **For each claim, an oracle — a specific way to check it from the outside.** Each one must:
   - not trust the system's own say-so — check git / the filesystem / herdr directly, not
     the command's own output;
   - not be destructive, or come with a cleanup check;
   - actually tell right from wrong, not just "something happened."

   Flag any check that only works by combining steps, or only holds for a moment (timing).
   If a claim has *no* outside check at all, say so up front — that's a spec defect. If the
   only check is a risky one: for a low-severity claim, warn and move on; for a
   merge-blocker, stop (or get the dev to supply a safe check) — don't ship something
   important you can't verify.
6. **A safe place to run, plus any tools.** A sandbox and the go-ahead for the dangerous
   cases (running things at once, half-finished teardown, colliding with a live team), and
   any tool plain bash can't reach.

**Not handed over:** the implementation, and the known cases dressed up as "the complete
test list."

## 2 · Planning — what QE does
- A task arriving means: start planning. Treat the handoff as input, never as the limit of
  what you test.
- The plan is the dev's handed cases *plus* the cases QE adds (positive, negative, corner).
  Additive — QE does not re-derive the dev's cases or diff against them.
- QE tests black-box: from the outside, through the interface, never reading the source.
  This is the method, not an option.
- The plan lives in `qa/SCENARIOS.md`. Its categories are prompts — you may mark one
  "N/A — reason" — with one exception: the "feature-specific failure modes" box is
  mandatory and must hold at least one real case.
- Each plan row is `Sn | action | expected observable | oracle | severity`. Results do not
  go on these rows (the plan is frozen); they go in a separate RESULTS block.
- Re-verifying after a fix: re-run the same frozen plan as a regression, and add new `Sn`
  rows for the fix (which freeze too). Don't start a blank plan.

### `qa/SCENARIOS.md` format
```
## handed              (dev/PM cases + results, carried in — the floor; ALL of them)
S1 | action | expected observable | oracle | sev
## added: positive     (valid paths the dev didn't list)   — prompt
## added: negative     (bad inputs)                         — prompt
## added: corner       (boundaries)                         — prompt
## partial / dirty state                                    — prompt
## concurrency                                              — prompt
## residue / teardown                                       — prompt
## feature-specific failure modes   — MANDATORY, at least one real Sn

## RESULTS             (the ONLY part you edit at run time)
S1: PASS/FAIL/WARN/SKIP | evidence
```
- The `Sn | …` rows are the frozen plan: id, action, observable, oracle, severity.
- A prompt category may be `N/A — reason`; the feature-specific box may not.
- `oracle` is the specific outside check; `sev` is P0–P3, set when you write the plan.
- Results go only in the RESULTS block, never back onto the frozen `Sn` rows. (At the
  transition the plan is copied outside `qa/` — see §4.)

## 3 · The gate — a two-state machine (a `team-guard` PreToolUse hook)
The hook decides the state fresh on every command, by looking at the files on disk. It
never remembers a state.

| State | How the hook detects it | Allowed | Blocked |
|---|---|---|---|
| **EXPLORE** | no valid frozen plan yet | read-only commands + messaging a teammate | any command that changes state |
| **VERIFY** | `SCENARIOS.md` is shape-valid and frozen | everything — run the plan | — |

- **Transition (one step in v1):** when `SCENARIOS.md` becomes shape-valid, the hook
  freezes it — copies it, with a hash, into its own directory outside `qa/` — and QE
  enters VERIFY. There is no reviewer step in v1; the completeness review is deferred
  (Eric's call — see Future enhancements).
- **Why read-vs-change, not a command count:** the danger before planning is *changing
  state*, not how many commands you run. Ten reads are harmless; one `team-rm` is not. So
  EXPLORE allows a fixed list of read-only commands (`ls`, `cat`, `grep`, `find`,
  `git log/status/diff/show`, `herdr … list/get`) and blocks everything else. Anything the
  hook can't classify is treated as a change and blocked — safer to over-block. QE can
  still poke around (reading) before it plans; actually running the system waits for VERIFY.

```sh
# Runs only for a QE workspace (identified by a role-state file). See §7 for fail-closed.
echo "$CMD" | grep -qE '^herdr agent (prompt|read) ' && exit 0   # messaging a teammate: always ok
frozen_plan_ok && exit 0                                         # VERIFY: changes allowed
is_read_only "$CMD" && exit 0                                    # EXPLORE: reads allowed
block "no changes before a frozen plan — write qa/SCENARIOS.md first (reading is fine)"
```

## 4 · Reconciliation — the closing check
When QE enters VERIFY, the hook has already frozen the plan's `Sn` rows (id, action,
observable, oracle, severity) in its own directory outside `qa/`. That frozen copy is the
source of truth.

QE runs the plan and fills the RESULTS block in the working `qa/SCENARIOS.md`
(`Sn: verdict | evidence`). At the end the hook compares RESULTS against the frozen `Sn`
set:
- every frozen `Sn` must have a result — no silent drops;
- severity is read from the frozen copy, so it can't be lowered afterward;
- QE may add new cases, but can't drop any below the frozen set.

**SKIP is not a free pass.** "Every case has a result" means nothing if QE can mark its own
added cases `SKIP(ran out of time)` and pass having tested only the floor. So:
- A P0 or P1 case can't be SKIP'd without an approval token — written by someone *other
  than* the QE (Eric or a teammate), outside `qa/`, tied to the frozen hash. An unapproved
  P0/P1 SKIP counts as a FAIL.
- A P2 or P3 case may be SKIP'd with a logged reason.

This is checked at reconciliation, not at the transition. It's also why we still need the
"QE can't write the token itself" infrastructure (decision **D6**) even though the review
is deferred.

## 5 · Severity → consequence
- **P0** blocks the merge (hard stop, escalate). **P1** blocks the ship. **P2** is tracked
  but doesn't block. **P3** is just logged.
- The highest-severity FAIL sets the overall verdict.
- Severity is the *consequence* of the case failing — not who wrote the case — and is set
  when the plan is written, then frozen.
- **[D3]** 4 levels (P0–P3) or 3?

## 6 · What v1 does NOT catch (accept this knowingly)
v1 enforces four things: the plan exists, the whole plan runs, severity can't be lowered,
and hard cases can't be skipped.

v1 does *not* enforce plan quality — a thin but correctly-shaped plan still passes. That's
the price of deferring the completeness review (Eric's v1 call). The quality backstops that
remain are the handoff (a solid floor, risk surface, and oracles) and a human glance at
`SCENARIOS.md` whenever one happens. Flagged so it's signed off knowingly.

Two things carry more weight now that the review is gone:
- The shape-check is the only automated gate on entering VERIFY. It catches an empty or
  malformed plan but not a shallow one. So its correctness matters — in particular it must
  not be fooled by category headers that appear inside code fences (see §7).
- SKIP-approval is the only place a human is involved in v1, and only on the SKIP path. A QE
  that marks everything PASS or FAIL never touches a human. Noted so the narrowness is
  explicit.

## 7 · Keeping the gate from silently failing
The worst outcome is the gate not firing and nobody noticing. Defenses:

- **Hooks work under skip-perms — proven, gating risk #1 retired (POC, 2026-12-20).** We
  ran a minimal PreToolUse hook against a headless `claude --dangerously-skip-permissions`:
  - It *fired* — the hook's input showed `"permission_mode":"bypassPermissions"`.
  - It *blocked* — `exit 2` stopped the command, and the model reported "The command was
    blocked by a PreToolUse hook."
  - Still unproven: the gate's actual logic (find the role, find `qa/`, read the plan,
    compare the frozen hash, check SKIP tokens), and that it works inside a herdr *pane*
    (team members run in panes, not headless). Those are build-and-test.
  - So the per-deploy liveness canary (below) must run in a real herdr pane, not headless.
  - Plan B if it ever regresses: run the QE *without* skip-perms behind a pre-approved read
    allowlist (the hook still blocks changes). Written down so a failed canary never leaves
    us without a plan.
- **Fail closed, not open.** If a workspace looks like a team member (its directory is a
  team worktree, or its label matches) but has no role-state file, block and alarm — don't
  default to "allow." A genuinely non-team workspace still allows, so Eric's own sessions
  are untouched.
- **Find the plan reliably** — resolve the `qa/SCENARIOS.md` path robustly; don't silently
  miss it.
- **Don't be fooled by code fences** — the shape-check must not match category headers that
  appear inside a fenced code block.
- **Liveness canary every deploy** — prove the gate actually blocks and allows, for real.

## 8 · Why the gate is hard to game
- **Frozen plan** — can't shrink it afterward to make reconciliation pass.
- **State read fresh each time** — can't flip to VERIFY and then delete the plan.
- **Oracle independent of the system** — can't pass on the system's own say-so.
- **Severity frozen** — read from the frozen copy; can't be lowered later.
- The "add at least 3 cases" and category rules are honor-system. In v1 they're backed only
  by reconciliation and a human glance; the review that would really enforce quality is
  deferred.

**Threat model (honest):** this defends against an agent cutting corners under momentum. It
does *not* defend against a deliberately malicious agent running with skip-perms (which
could delete the hook's own files). That's out of scope.

## Future enhancements (deferred from v1)
- **Completeness review, with its own token.** A reviewer (a human or a second agent) checks
  `SCENARIOS.md` for real hunting, a real feature-specific box, and sane severities (an
  easy-pass QE rates everything P3). It would be enforced as a two-step transition:
  shape-valid → freeze (still read-only, waiting for review) → reviewer approval token
  (outside `qa/`, tied to the frozen hash, which the QE can't forge) → VERIFY. The token
  infrastructure it needs is already in v1, pulled in by the SKIP-approval token (D6).
- This closes the v1 gap in §6: it would gate plan *quality*, not just existence and
  execution.

## Wiring (a change to the spawn path — gets a live smoke)
1. **Stamp the role at spawn** — `roster.ensure_team` writes
   `~/.local/state/agent-team/roles/<ws> = role`; `remove_team` deletes it. Cheap.
2. **Register the hook for team members only** — `claude --settings <file>` per member
   (confirm the flag works); fallback is the repo's `.claude/settings.json`, which is safe
   because the hook does nothing without a role-state file.
3. **Staged** — only the QE planning rule is on; the rest of `team-guard` stays off.

## Verification plan
- Unit tests: `plan_valid`, `is_read_only`, how the state is derived, the reconciliation diff.
- Acceptance (real herdr, no agents): the role is stamped at spawn and removed at teardown.
- **Live smoke (required):** the skip-perms canary (hook fires); QE blocked on a change with
  no plan, allowed after a valid frozen plan; fail-closed on a team workspace missing its
  stamp; reconciliation flags an unrun `Sn`.
- **QE attacks its own gate** — tries the bypasses it listed.

## Implementation plan (after review)
1. `plan_valid_and_frozen` + `is_read_only` + plan-freeze + reconciliation + fail-closed, in
   `bin/team-guard` (the `qe` case), staged on.
2. Stamp the role in `roster`/`startup`; clean it up in `remove_team`.
3. Register the hook for members (confirm `--settings`); run the skip-perms canary first.
4. Adopt `qa/SCENARIOS.template.md` as the version-controlled canonical template (home it in
   the repo, e.g. `roles/`), and have `ensure_team` copy it into each QE's `qa/` at spawn
   (the way `qa/CLAUDE.md` is). It must not live only in a throwaway `qa/`. Keep the
   template, `roles/qe.md`, and this spec in step: frozen plan rows, results in a separate
   RESULTS block, reconcile against the frozen copy.
5. Rewrite the dev→QE handoff in `roles/developer.md` and `roles/pm.md` — the six handoff
   items; examples with results as the floor, not the scope; the sharpened oracle; flag any
   claim with no outside check.
6. Tests (unit + acceptance), live smoke + canary in a real herdr pane, QE's self-attack.
   (The completeness-review step is deferred — see Future enhancements.)
7. Changelog, and fold the decision into `docs/teams-spec.md`.

## Open decisions for Eric
- **D0** Gating risk #1 (hooks under skip-perms) is retired by the POC for the primitive;
  the gate's real logic and the herdr-pane context still need the build-time live smoke. FYI,
  no decision needed.
- **D1** Turn on the hook infrastructure now (stamp the role at spawn + register the hook),
  staged to this gate only?
- **D2** Confirm the read/mutate split instead of a command count.
- **D3** Severity: 3 levels or 4 (P0–P3)?
- **D5** Final category list; scope (teams only, or also the deferred standing QE).
- **D6** The SKIP-approval token (§4) needs the QE unable to write outside `qa/`. Does the
  staged rollout include the `qe` write-boundary rule, or only the scenarios rule? (The
  review needed this too, but the review is deferred — D6 stays, justified by SKIP-approval.)
- *(D4, "who runs the completeness review," is deferred with the review — see Future
  enhancements.)*

## Appendix A — a worked handoff (the team-layout feature)
Not a pass/fail script; the floor, plus what QE needs to hunt above it.

> **Interface.** From `/Users/eric/projects/agent-team`: `team-dev-qe [tier] [--name <id>]`
> creates a dev+qe team; `team-ls`; `team-rm <teamkey>`. teamkey = `dq` or `dq-<id>`.
>
> **Known cases, with results (the floor — all I know):**
> - `team-dev-qe --name foo` → 3 worktrees `worktrees/dq-foo{,-qe,-review}` on branches
>   `ag/dq-foo{,-qe,-review}`, 3 sidebar lines `AG_dq-foo{,_qe,_review}`, one agent each; the
>   QE agent's cwd ends in `/qa`.
> - Commit in the dev worktree → the reviewer worktree sees it via git, no push; an
>   uncommitted change does not.
> - Run it again with the same name → no-op, still those 3.
> - `team-rm dq-foo` → all 3 worktrees, lines, and branches gone.
>
> **Invariants.** git status stays clean; agent names are globally unique; teardown leaves
> nothing behind.
>
> **Risk surface.** changes shared git state; depends on spawn timing; shares the prefix
> namespace; a past bug left branches behind.
>
> **Oracle per claim.** worktrees → `git -C <repo> worktree list` (not the command's own
> output); tells count and paths apart. isolation → `git -C <review-wt> log <devbranch>`
> *(hazard: needs two steps combined)*. residue → sweep `git worktree list` +
> `git branch --list 'ag/dq-foo*'` + `ls worktrees/`. QE cwd → the cwd field in
> `herdr agent list`. spawn readiness *(hazard: timing)*.
>
> **Safe env.** use a throwaway `--name`; a scratch repo in `/tmp` for destructive cases;
> bash + git + herdr are enough.
>
> **Not given.** the implementation, or these cases framed as the complete test list.

QE carries that floor in, then adds (black-box): a name collision with a live team, a
`--name` with a slash, a half-finished teardown (one member worktree removed by hand), two
teams racing on the same name, a repo that shares the prefix, and so on. The handed cases
plus these are the plan.

## Appendix B — text for `roles/qe.md` (apply at build, not now)
Kept here so the spec, the template, and the role agree on paper. Not yet written into the
live `roles/qe.md` — it describes a gate that doesn't exist yet, so adding it now would
mislead a spawned QE. Applied in implementation step 5.

> ## The plan file and the gate
> Your plan is `qa/SCENARIOS.md`, in two parts that never mix:
> - **`Sn` definitions**, one per line: `id | action | expected observable | oracle |
>   severity`. When the plan first becomes well-formed, the gate copies these lines outside
>   `qa/`; that copy is the authority. Severity is set here once and read only from that copy
>   afterward — you cannot lower it later.
> - **RESULTS block**, filled during VERIFY: `id | PASS|FAIL|WARN|SKIP(reason) | evidence`.
>   Results never touch the definition lines and never restate severity.
>
> At the end the gate compares your RESULTS against the frozen `Sn` set: every frozen `Sn`
> must have a result (no silent drops); none added or removed after the freeze (no shrinking).
> The verdict is the highest-severity FAIL, read from the frozen copy.

## Confidence
- Forces the plan to exist and to be fully run; watches for state changes: **high** (it's all
  grounded in files on disk).
- Prevents the two exact failures (skipping planning; stopping at the floor): **high.**
- Raises plan quality: **moderate in v1** — a solid floor, required added cases, the
  sharpened oracle, reconciliation, and no-skip-on-hard-cases all help, but the real quality
  layer (the completeness review) is deferred, so a thin-but-valid plan still passes. Closed
  when the review lands.
- Wiring lands without breaking the spawn path: **medium** until the live smoke. The biggest
  unknown — do hooks fire and block under skip-perms — is now proven yes, so the approach is
  sound; the remaining risk is the spawn-path seam (stamp + registration), which has bitten
  us before.

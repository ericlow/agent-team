# Changelog

Newest first, grouped by date (`YYYY-MM-DD`). Each entry is a **what** line (≤120 chars) plus an indented **why** line (≤120 chars).

## 2026-12-27

- CLAUDE.md: hard rule — never force-push / rewrite a shared branch; reconcile divergence by merge, fix a bad commit by revert
  - why: a parallel session's commit (df10308) would have been silently destroyed by a force-push; on a shared branch a forced update is data loss, not cleanup
- new `team-add <dev|qe|review|pm|sre> [tier]` adds a fresh clean-context member to a running team; a duplicate role is numbered (dev→dev2)
  - why: needed parallel / fresh-context members (a 2nd dev, a clean QE) on a live team without tearing it down — previously only hand-poked via the library (the SRE/PM adds this session)
  - why: infers the team from the caller's worktree (a member adds to its own team), else `--team`; a numbered role keeps base behaviour via `naming.base_role` (dev2 takes a tier, qe2 is still an adversarial Opus QE in its own `qa/`)

## 2026-12-25

- CLAUDE.md: testing agent-team (esp. a QE hunt on team-dev-qe) must tear down every herdr team/agent/window it spawns — project-specific, not in roles/qe.md
  - why: the QE's corner-case hunt left ~13 throwaway /tmp team windows in shared herdr; this cleanup is unique to agent-team (its system-under-test IS herdr agents), so it doesn't belong in the shared QE role every ordinary-app team inherits
- a herdr failure shows a human line, never raw command+JSON — concurrent-run lock contention maps to "another team operation is in progress; wait and re-run"
  - why: QE re-verify found the no-raw-JSON fix covered the file-at-path case but not herdr lock contention (`worktree_operation_in_progress`) — same class, different code path
- team create is all-or-nothing: a member failing mid-create rolls back the agents/worktrees/branches already made, keeping reused ones
  - why: a QE corner-case hunt found a partial failure left a LIVE dev agent + orphan worktree + two dangling branches behind an exit-1 "failure"
- team commands fail cleanly (not a traceback) on a non-git cwd and on a file where a worktree path should be; team-rm sweeps half-created branch residue
  - why: same QE hunt — non-git cwd tracebacked (herdr ran before any guard); a file at the worktree path leaked raw herdr JSON; team-rm left a dangling member branch
- team commands fail cleanly on a repo with no commits — actionable "make an initial commit" message, not a HerdrError traceback
  - why: a fresh `git init` has an unborn HEAD, so `git worktree add --base HEAD` died with a raw traceback; starting a team on a brand-new repo is common (hit on Kindle-Dashboard)

## 2026-12-24

- roles/sre.md: SRE writes its plan/status/reports in plain language — define terms at first use, one idea per sentence
  - why: the first real observability.md drifted dense despite `_common`'s plain-writing rule, which is framed for "reports" not the documents the SRE authors

## 2026-12-23

- Add an opt-in SRE production-monitor (`team-dev-qe --sre`); the Dev now owns post-merge production validation before handoff to it
  - why: a merge auto-deployed overnight and prod's first run stormed (300s timeout→3x retry→triple posts), unseen till morning — no role owned the prod watch and "merged+preprod-green" was reported as done
  - why: SRE self-paces an in-agent wake — no external cron to orphan on teardown — reading a per-project `docs/observability.md` the Dev appends to per feature; reports to the Dev only on issues, never alerts
- CLAUDE.md: define the dev agent's role — drive child teams, diagnose misses, fix the system or repo hints (not the agent)
  - why: the role was unwritten, so each ephemeral session re-derived its purpose and method instead of starting from it
  - why: fixes land where they generalise — all-project in roles/, one-off in a project's CLAUDE.md — else shared roles bloat

## 2026-12-22

- team-dev-qe is robust to leftover worktrees: `ensure_team` clears an orphan `worktrees/<tk>` dir+branch before recreating, and REUSES a path already held by a live herdr member instead of recreating it (AGE-203)
  - why: a run that died after `git worktree add` but before herdr registered the workspace left the worktree behind; the next create hit `fatal: '<path>' already exists` and the whole command aborted, forcing a manual `git worktree remove` + `git branch -D` to unblock
  - why: idempotency keys off the Dev label, so a partial team (Dev gone, QE/Reviewer still live) looked "down" and rebuilding recreated the live QE path → same abort in an adjacent state (QE found this); reusing live members restores only the missing ones
  - why: `_bound_ws` drives both — clear only when no live member is bound (never nuke a running member), reuse when one is — reconciling herdr workspace state with git worktree state, which drift apart on a mid-create failure
- team-rm removes the empty in-tree `worktrees/` dir once the last team is gone, so it doesn't linger as a stray gitignored shell
- clear_stale_worktree never deletes a branch with commits beyond base, and refuses any path outside `<repo>/worktrees/` (AGE-203)
  - why: the orphan-clear did an unconditional `git branch -D`; after a herdr-server restart the Dev's worktree+branch survive with no live workspace, so a re-run would clear the "orphan" and silently destroy committed work (reviewer found this; recoverable only via reflog). A real orphan is an empty branch at base — still cleared; a branch with work now aborts with an actionable message
  - why: the path guard is defense-in-depth so a future caller bug can't point the `rm -rf`/`worktree remove` at the main checkout
- developer.md: a feature's unit-of-correctness ALWAYS includes its full internal footprint (DB rows, files, state, messages) — not just the user-facing surface — even when the diff only touches presentation; checked by identity over the full set, not a sample
  - why: measured — a 3x repeatability test showed feed→DB identity matching happened in only 1/4 runs; the variance was the DEV scoping the contract to "the header", so QE rigorously tested the links and never claimed (or checked) ingestion
  - why: the QE evidence-discipline fix is robust, but an agent shrinks SCOPE to the cheapest the contract allows — so the scope must be pinned on the dev side, not left to the QE to expand
  - why: after the fix, a 3x rerun flipped feed→DB-by-default from 0/3 to 3/3 — the dev scoped ingestion in every time and the QE did the source→store identity match unprompted (2 full-set, 1 sampled)
- Plain-words rule now explicitly covers PR descriptions, commit messages, issues, and docs — not just chat replies
  - why: PR bodies drifted into conversation shorthand ("unit of correctness", "source→store identity match") that a cold reviewer — or anyone else on a shared repo — can't parse; these artifacts outlive the chat and reach people who were never in it
- Add `docs/self-validating-role-changes.md`: the method behind the QE role fixes — edit the team's own role, then measure the change on fresh throwaway teams running a real task
  - why: validating a prompt change on isolated fresh instances is how we told a real improvement from a better-sounding one — the same task went 0/3 → 3/3, and the spread across trials is what revealed the cause was dev scoping, not the QE
  - why: the agent-team optimized its own roles while driving a separate team that was validating code — a reusable loop (change the tool, validate on disposable copies of the tool) worth recording, not leaving in a chat log

## 2026-12-21

- QE standard of evidence: a P0/golden-path claim needs a specific check on EVERY available value — expected established independently (read or derived), both values shown; counts/totals/tallies/self-reports banned
  - why: measured — QE passed PR #75 on `articles_found=70` matching its own summed feed count (70), never matching one live article to one DB row; a matching total is a coincidence, proof of nothing about which items
  - why: the model is lazy — it hugs whatever floor a rule sets, so per-feature rules (data rule, UI rule) just relocate the floor; one general "specific value, independently established, shown, every value" closes aggregates, samples-of-one, and tallies at once
  - why: "10/10 matched" is itself a count no one can re-check, so the reviewer grades evidence (specific + complete) by reproducing one shown value — self-discipline doesn't bind a lazy agent, an external re-check does
- Reviewer now grades QE evidence quality (specific + complete), not just that a test plan exists; dev handoff must declare the unit of correctness, the full value set, and how each expected value is established

## 2026-12-20

- Comms: "think in names, write in plain words" added to `roles/_common.md` + project `CLAUDE.md` (deliberately NOT global)
  - why: a flat "no jargon" ban fought how the model reasons (it names ideas anyway) and got ignored; reframing as think-then-translate matches the workflow so it sticks
  - why: kept out of personal global config on purpose — these repos are shared with others, so plain-speak is set per-project, not imposed from one person's machine

## 2026-12-19

- Teams model: `team-dev-qe`/`team-pm-dev-qe` build a self-contained team (Dev+QE+Reviewer[+PM]) as ONE in-tree worktree PER MEMBER, each its own clickable line under the repo-root anchor (supersedes same-day "members as tabs")
  - why: tabs in one workspace were unreachable — the herdr TUI can't surface non-active tabs as their own lines, so QE/Reviewer couldn't be clicked into and a finished member showed no distinct status light
  - why: dropped the shared checkout — QE is a black-box tester barred from reading source and the Reviewer reviews committed snapshots, so neither needs the Dev's uncommitted work; members read its commits via the shared git object store, no push
  - why: a dev should never expose incomplete work — the Dev commits to trigger review/QE (best practice), which removes the only thing the shared checkout bought: peeking at unsaved scratch
- QE member now boots in its worktree's `qa/` (cd the pane before agent start), restoring source isolation
  - why: QE black-box verification caught it — `worktree_create` roots the pane at the worktree root, so the QE loaded the repo CLAUDE.md (not its qa/ role) with the full source in cwd
- team-rm now deletes each member's branch, not just its worktree
  - why: `herdr worktree remove` leaves the branch, so repeated create/remove cycles accrued dangling `ag/<tk>-qe`/`-review` refs
- pytest: restrict collection to `tests/` (ignore in-tree `worktrees/`) so bare `pytest` still works when teams exist
  - why: each member worktree is a full checkout with its own tests/, so `pytest` from the repo root died on duplicate test modules
- Reviewer is now in every team (Dev↔Reviewer); teams are keyed (mode, name) and idempotent — re-running a mode is a no-op, `--name` makes a new team
- Add `team-ls` + `team-rm <teamkey>` (clean teardown via `herdr worktree remove` — closes the teardown gap QE flagged)
- Add an acceptance-test layer (real herdr, no agents) for team create/idempotency/teardown — a regression guard that a faked herdr can't give
- Standing agents now pre-accept the trust dialog (`claude_trust`), so PM/TL/Reviewer boot clean in a fresh checkout instead of blocking on the prompt

## 2026-12-17

- QE upgraded to Opus with mandatory planning phase before execution
  - why: a Sonnet QE with no planning gate defaults to the golden path — the same scenario the dev already verified — making QE redundant rather than adversarial
  - why: separating planning from execution preserves adversarial reasoning quality, but concurrent workers risk state interference on a shared system under test — single Opus agent is the right tradeoff for now

- next_worker_id counts on-disk worktree branches, not just live workspace labels, when picking a worker id
  - why: an orphaned worktree (branch on disk, workspace closed) was invisible, so the next spawn reused its id
  - why: that collided on `worktree create` ("already exists") and crashed the whole launch — a repo could never spawn that tier again
- CLAUDE.md: a live spawn-path smoke is now part of "done", not just a noted option
  - why: a prefix-collision bug passed all unit tests (faked herdr) and surfaced only live — the fake can't reproduce global name uniqueness/timing/seam
- Disambiguate colliding 2-letter prefixes: resolve_prefix bumps a second same-prefix repo to ZQ2/ZQ3, stably
  - why: herdr agent names (zq-qe, zq-pm) are global, so two repos sharing a prefix made the second's standing agent fail to start — caught live
  - why: kept naming.py pure (the test crown jewel) — the stateful resolution lives in roster, which cli._ctx routes through
- Repo-scope the standing-agent lookup (_ws matches by the resident agent's cwd), so same-prefix repos can't reuse each other's QE/PM
- Dev+QE pair modes share one worktree: QE is rooted in the dev worktree's qa/, not the main checkout
  - why: qa/ is gitignored per-checkout scratch, so a tool the dev dropped in its own ./qa/ was invisible to a QE on another checkout
  - why: co-locating QE with the deploy + handoff tool removes the cross-checkout absolute path the old contract silently depended on
- Add a pre-build alignment pass to the dev↔QE contract: dev states interfaces, QE names tool needs + confirms the issue is testable
  - why: pulls the `no agreement` gate before implementation — catching an untestable issue after build+deploy is the expensive path
  - why: holds the adversarial line by sharing only the interface (not the implementation) and never the method, so the dev can't build to pass
- Role tool-handoff is now location-agnostic ("drop it where QE works") instead of a hardcoded {{REPO}}/qa/ path
  - why: "where QE works" differs by mode (worktree qa/ for the pair, checkout qa/ in team-up); QE announces it in the alignment pass

## 2026-12-16

- Port the CLI from bash to a Python package (agentteam/); retire the bash scripts + lib/common.sh (keep bin/team-guard)
  - why: growing stateful orchestration hit recurring bash-only bugs (SIGPIPE, heredoc, arrays) a typed lang avoids
  - why: gives a real test seam — 32 unit tests (naming, herdr choke point, startup control-flow, pool) bash never had
  - why: AG_QE independently verified the port (7 PASS, 1 spec-gap WARN) on throwaway repos before bash was removed
- herdr access goes through one Python choke point (shell=False + json.loads), killing the pipe/SIGPIPE bug class
- install now creates a venv + pip install -e . + symlinks console scripts; no jq dependency (JSON parsed natively)

## 2026-12-15

- team-dev-qe / team-pm-dev-qe are now task-less roster-boot commands (like team-up): agents come up idle, you drive
  - why: they compose team members, not deliver tasks — a task arg conflated "who's on the team" with "what to do"
- team-worker arms the backstop only when a task is given, so an idle boot doesn't start a watch with nothing to report
- QE now runs under a two-sided Handoff Contract with the issue as the spec; dev/QE handoff texts carry the dev's side
  - why: adds hard gates — not-deployed or no verifiable expectations blocks QE, so it can't pass an unready feature

## 2026-12-14

- Add adversarial QE role (`roles/qe.md`); `team-up` now also boots QE — it verifies behaviour from outside the code
  - why: downstream checks (row counts, logs) can pass even when the scraper silently returns 0 items from a source
  - why: its instructions prescribe no verification method on purpose, so it finds failures the dev didn't anticipate
- Add `team-dev-qe` (dev worker + QE) and `team-pm-dev-qe` (PM + dev + QE) modes; tier defaults to Sonnet
  - why: most changes need verification but not the full standing team; `team-dev-qe` is the day-to-day workhorse
- QE boots in `<project>/qa/` (rendered from `roles/qe.md`) with a symlinked `.env`; dev drops a black-box tool there
  - why: the feature-owning team must give QE a runnable way to exercise it without exposing source (black box + demo)
  - why: an empty `qa/` as QE's cwd is the isolation — one source of truth (qa/CLAUDE.md), no ambient implementation
- team-guard: the `qe` role may write only under `qa/`, never application source (dormant until the guard is wired)
  - why: QE must write `spec.md`/reports yet stay adversarially separated from the implementation it verifies

## 2026-12-12

- Default to Sonnet when no tier is named; opus/haiku must be named explicitly, and opus prints a cost note
  - why: Opus measured ~2-3x Sonnet working-tokens for often less output, so the cheaper tier should be the default
  - why: the actor is the TL agent, so the default + role rule are the real levers, not a (weak) confirmation prompt
  - why: kept autonomous (no hard human gate on opus) per Eric; positional `opus` + cost note is the auditable marker
- Retry `herdr agent start` (up to 3x, 3s apart) so a worker reliably comes up instead of silently failing to launch
  - why: measured 6/10 first-attempt but 10/10 with retry — fixes the "every other spawn" worker failures
  - why: root cause is a pane-not-ready race (herdr needs the shell at its prompt), not the bypass prompt
  - why: trust pre-seed already pre-empts the bypass warning, so spawns boot clean — retry closes the last gap
- TL role: "design and delegate, don't type" — write the spec + review; workers implement, including scaffolds
  - why: measured A/B — a worker built the same ~12-file scaffold for ~141k working tokens vs ~250-400k lead-seat
  - why: the lead session carries huge context (47M cache-read here) re-read every turn, so typing from it is costly
  - why: a fresh worker starts near-zero context (~2-3x cheaper at equal quality) and removes the TL as a bottleneck
- TL role: decompose and parallelize by default; go solo only for one coupled unit, with a contract-first keystone
  - why: workers on disjoint seams (folders/modules) build simultaneously with zero collisions — the common case
  - why: splitting one tightly-coupled unit adds conflict + integration cost beyond the savings (Brooks's law)
  - why: committing shared interfaces/schema/API before fan-out lets parallel branches build against a fixed contract
- PM/TL roles: decide reversible/trivial things silently; escalate only material (scope/budget/privacy/irreversible)
  - why: constant check-ins on trivia waste expensive lead/PM turns and bury the decisions that actually need Eric
  - why: material = changes scope/spec, spends budget, crosses a privacy/cost boundary, or is hard to undo
- Add `team-pool` and a per-tier availability line in `team-task` (free vs busy workers by model tier)
  - why: reuse is tier-aware (a Sonnet worker can't serve an Opus task), so the TL must see free tiers before spawning
- Startup gating: shorten worker start-wait to 15s so the bypass-prompt auto-answer runs promptly, not after a stall
  - why: the 120s start-wait ran before the auto-answer, so a blocked worker looked hung ("not ready") for two minutes
- Changelog entries now carry a `why:` line alongside the what
  - why: a one-line what loses the intent behind a change; the reason is what future readers actually need
- Add `team-task` (reuse-first): hand a task to an idle worker of the same tier; spawn a new one only when none is free
  - why: `team-worker` made a new worktree every call, so finished-but-idle workers piled up (5 in one session)
- Worker pool: reset a reused worktree to a clean slate on the latest base (fresh branch) before the next task runs
  - why: a reused worktree still holds the prior task's branch and files; a task must never start on dirty/stale state
- Startup gating: pre-accept trust/bypass prompts and wait for interactive_ready before sending the task prompt
  - why: workers launched into a trust/bypass prompt and the task prompt fired blindly was lost before they were ready
- Auto-backstop: `team-task`/`team-worker` background `team-watch`, which pings the TL on completion (two-phase wait)
  - why: the TL had to remember to run `team-watch` per spawn; a missed one meant a silent worker went unnoticed
- Regroup worker labels to `<PREFIX>_dev-<Model>-<ID>` so they sort under the roster, not next to `<PREFIX>_PM`
  - why: `-` sorts before `_`, so `<PREFIX>-Sonnet-N` landed next to `<PREFIX>_PM` and looked attached to the PM
- Fix false "herdr server is not running" from `pipefail` + `grep -q` SIGPIPE; add `hh_server_running` helper
  - why: `grep -q` closed the pipe on match, SIGPIPE'd herdr, and pipefail read the non-zero exit as "server down"
- team-up: give agent startup a 120s timeout, and don't let one agent's failure abort the rest of the roster
  - why: opus + many MCP servers exceed the 30s default, and `set -e` killed the boot after the first agent failed
- Add `uninstall`; `install` now explains what it does and links all four commands (incl. `team-task`)
  - why: install was undocumented manual `ln` commands with no clean way to back them out

## 2026-12-11

- Add root `install` script and point README/CLAUDE.md at it instead of manual `ln` commands
  - why: a hidden `bin/` script and copy-paste `ln` lines were easy to get wrong; one root command is clearer
- Add `CLAUDE.md` and `bin/team-guard` (PreToolUse role-permission hook; not yet wired to a role-state file or settings)
  - why: start enforcing role limits (PM/reviewer can't edit) in code, not just by prompt convention

## 2026-12-09

- Initial project-agnostic herdr team layer: `team-up`, `team-worker`, `team-watch`, `roles/`, `lib/common.sh`
  - why: stand up a reusable PM/TL/dev agent team for any repo without per-project wiring

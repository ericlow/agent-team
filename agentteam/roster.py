"""Orchestration: render roles, ensure standing agents + QE, spawn/reuse workers.

State-mutating commands over herdr/git (vs pool.py's read-only queries). The
spawn/retry/await-ready/trust mechanics live in startup.py; this module wires
them into the roster/worker operations the CLI exposes.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import gitutil, herdr, naming, pool, startup

_ROOT = Path(__file__).resolve().parent.parent
ROLES_DIR = _ROOT / "roles"
RENDERED_DIR = _ROOT / ".rendered"

_STANDING_STATES = {"idle", "working", "blocked", "done"}

# --- QE planning gate wiring (see docs/qe-planning-gate-spec.md) -------------
# team-guard is a PreToolUse hook that reads the agent's role from a state file
# keyed by herdr workspace id. We stamp only the QE (v1 is staged to the QE gate),
# and install the hook on the QE's Claude via a rendered --settings file.
_STATE_DIR = Path.home() / ".local/state/agent-team/roles"


def _stamp_role(ws: str, role: str) -> None:
    """Record <ws> -> role so team-guard knows this workspace's role. Best-effort."""
    try:
        _STATE_DIR.mkdir(parents=True, exist_ok=True)
        (_STATE_DIR / ws).write_text(role)
    except OSError:
        pass


def _unstamp_role(ws: str) -> None:
    try:
        (_STATE_DIR / ws).unlink()
    except OSError:
        pass


def _hook_settings_file() -> str:
    """Render (once) a Claude settings file that installs team-guard as a PreToolUse
    hook, and return its path. The hook no-ops unless the workspace is stamped."""
    RENDERED_DIR.mkdir(parents=True, exist_ok=True)
    out = RENDERED_DIR / "team-guard-settings.json"
    guard = str(_ROOT / "bin" / "team-guard")
    out.write_text(json.dumps(
        {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": guard}]}]}}))
    return str(out)


def _fill(text: str, repo: str, pfx: str) -> str:
    lc = pfx.lower()
    return (text.replace("{{REPO}}", repo).replace("{{PREFIX}}", pfx)
                .replace("{{PREFIX_LC}}", lc)
                .replace("{{PM}}", f"{lc}-pm").replace("{{TL}}", f"{lc}-tl"))


def _common() -> str:
    """Shared doctrine prepended to every role prompt (e.g. the communication
    rule). The one place it propagates to every team member, in any target repo."""
    return (ROLES_DIR / "_common.md").read_text()


def render_role(role: str, repo: str, pfx: str) -> str:
    """Fill a roles/<role>.md template (prefixed with the shared doctrine) and
    write it under .rendered/. Mirrors hh_render_role. Returns the rendered path."""
    src = _common() + "\n\n" + (ROLES_DIR / f"{role}.md").read_text()
    RENDERED_DIR.mkdir(parents=True, exist_ok=True)
    out = RENDERED_DIR / f"{pfx}-{role}.md"
    out.write_text(_fill(src, repo, pfx))
    return str(out)


def qa_setup(repo: str, pfx: str, qa_dir: str | None = None) -> str:
    """Render roles/qe.md into <qa>/CLAUDE.md and symlink .env. Returns the qa dir.

    `qa_dir` defaults to <repo>/qa (standing QE in team-up). In the dev+QE pair
    modes it is the dev worktree's qa/, so QE shares the worker's worktree and
    reads any black-box tool the dev drops in ./qa/ with no cross-checkout path.
    """
    qa = Path(qa_dir) if qa_dir else Path(repo) / "qa"
    qa.mkdir(parents=True, exist_ok=True)
    # {{REPO}} in qe.md is only the "you run in <REPO>/qa/" cwd line — fill it
    # with qa's real parent so it's literally true in either mode.
    (qa / "CLAUDE.md").write_text(
        _fill(_common() + "\n\n" + (ROLES_DIR / "qe.md").read_text(), str(qa.parent), pfx))
    env = qa / ".env"
    src = Path(repo) / ".env"
    if not env.exists() and src.exists():
        try:
            # absolute: a fresh worktree's qa/ has no ../.env of its own, so
            # point back at the main checkout's .env for DB creds.
            env.symlink_to(src.resolve())
        except OSError:
            pass
    # Seed the test-plan template (the QE fills it; the gate stays closed until it
    # has >=3 real numbered cases — the template's example rows are commented out).
    tmpl = ROLES_DIR / "SCENARIOS.template.md"
    dst = qa / "SCENARIOS.md"
    if tmpl.exists() and not dst.exists():
        dst.write_text(tmpl.read_text())
    return str(qa)


def _repo_paths(repo: str) -> list[str]:
    """Every on-disk dir that belongs to `repo`: its root + all its worktrees.
    Longest-first so prefix checks match the most specific path."""
    paths = {str(Path(repo).resolve())}
    for w in herdr.worktrees(repo):
        if w.get("path"):
            paths.add(str(Path(w["path"]).resolve()))
    return sorted(paths, key=len, reverse=True)


def _in_repo(cwd: str | None, repo_paths: list[str]) -> bool:
    if not cwd:
        return False
    c = str(Path(cwd).resolve())
    return any(c == p or c.startswith(p + "/") for p in repo_paths)


def _ws(label: str, repo: str | None = None) -> dict | None:
    """Find the workspace with `label`. When `repo` is given, only match one that
    belongs to THIS repo — so two repos sharing a 2-letter prefix (hence the same
    `<PFX>_QE`/`<PFX>_PM` label) never match each other's standing agents. Repo
    membership is keyed off the resident agent's cwd (or the workspace's worktree
    root when no agent has started yet)."""
    cands = [w for w in herdr.workspaces() if w.get("label") == label]
    if repo is None:
        return cands[0] if cands else None
    rp = _repo_paths(repo)
    agents = {a.get("workspace_id"): a for a in herdr.agents()}
    for w in cands:
        a = agents.get(w.get("workspace_id"))
        if a:
            if _in_repo(a.get("cwd"), rp):
                return w
        else:  # no agent yet — fall back to the enclosing worktree's root
            if _in_repo((w.get("worktree") or {}).get("repo_root"), rp):
                return w
    return None


def resolve_prefix(repo: str) -> str:
    """The effective label/name prefix for `repo`. Normally `naming.prefix(repo)`
    (2 letters from the folder), but herdr agent NAMES must be globally unique, so
    two repos sharing a 2-letter prefix (e.g. 'zebra' and 'zoo' → 'ZQ') would both
    want agent `zq-qe` and the second would fail to start. When the base prefix is
    already held by a DIFFERENT repo, bump it (ZQ → ZQ2 → ZQ3). Stable: a repo that
    already owns agents under a variant keeps resolving to that same variant."""
    base = naming.prefix(repo)
    rp = _repo_paths(repo)
    agents = herdr.agents()

    def claim(cand: str) -> str:
        pl = cand.lower() + "-"               # every agent name starts <pfx>- (zq-qe, zq-sonnet-1)
        mine = other = False
        for a in agents:
            if a.get("name", "").startswith(pl):
                if _in_repo(a.get("cwd"), rp):
                    mine = True
                else:
                    other = True
        return "ours" if mine else ("other" if other else "free")

    cands = [base] + [f"{base}{i}" for i in range(2, 10)]
    claims = {c: claim(c) for c in cands}
    for c in cands:                           # keep what's already ours, wherever it sits (stability)
        if claims[c] == "ours":
            return c
    for c in cands:                           # else the lowest slot free of another repo
        if claims[c] == "free":
            return c
    return base                               # all taken (pathological) — let the start fail loudly


def _pane_of(ws_id: str) -> str:
    ps = herdr.panes(ws_id)
    return ps[0]["pane_id"] if ps else ""


def _bound_ws(repo: str, path: str) -> dict | None:
    """The LIVE herdr workspace bound to the git worktree at `path`, or None.

    Two uses in ensure_team: a worktree is only safe to clear+recreate when this is
    None (an orphan from a run that died mid-create is — a live member is not); and
    when it IS set, that member is already up and must be REUSED, not rebuilt. The
    latter is the partial-live case QE found (AGE-203): if only the Dev worktree was
    removed and QE/Reviewer stayed live, idempotency-on-the-Dev-label thought the team
    was down and recreating the live QE path aborted. Reuse restores only the gaps."""
    target = str(Path(path).resolve())
    live = {w.get("workspace_id"): w for w in herdr.workspaces()}
    for wt in herdr.worktrees(repo):
        if wt.get("path") and str(Path(wt["path"]).resolve()) == target:
            return live.get(wt.get("open_workspace_id"))
    return None


def _live_ws_at(repo: str, path: str) -> bool:
    """True if a live herdr member occupies the worktree at `path`."""
    return _bound_ws(repo, path) is not None


def backstop(name: str, tl: str, timeout_ms: int = 1800000) -> None:
    """Launch team-watch in the background so the TL is pinged on completion."""
    try:
        logdir = Path.home() / ".local/state/agent-team/watch"
        logdir.mkdir(parents=True, exist_ok=True)
        log = open(logdir / f"{name}.log", "w")
        subprocess.Popen(["team-watch", name, str(timeout_ms), "--notify", tl],
                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    except Exception:
        pass  # best-effort, like the bash nohup backstop


def ensure_standing(label: str, model: str, role: str, repo: str, pfx: str) -> bool:
    """Ensure a standing agent (PM/TL/REVIEW) exists in the repo checkout. Idempotent."""
    name = naming.standing_name(label)
    w = _ws(label, repo)
    if w:
        status = w.get("agent_status")
        if status in _STANDING_STATES:
            print(f"• {label} already up ({status}) in {w['workspace_id']}")
            return True
        pane = _pane_of(w["workspace_id"])
        print(f"• {label} exists with no agent — starting {model}")
    else:
        pane = herdr.workspace_create(repo, label)
        print(f"• created {label} — starting {model}")
    if not pane:
        print(f"  ! could not resolve a pane for {label}")
        return False
    rolefile = render_role(role, repo, pfx)
    startup.claude_trust(repo)   # pre-accept the trust dialog; a standing agent runs
                                 # WITHOUT skip-permissions, so it would otherwise block
                                 # on the prompt in a not-yet-trusted checkout.
    if startup.start_worker(name, pane, model, role_file=rolefile, skip_permissions=False):
        print(f"  started {name}")
        return True
    print(f"  ! {name} failed to start — inspect: herdr pane read {pane}")
    return False


def ensure_qe(repo: str, pfx: str, qa_dir: str | None = None) -> bool:
    """Ensure the adversarial QE is up, rooted in its qa/. Idempotent.

    `qa_dir` lets the dev+QE pair modes root QE in the dev worktree's qa/ so the
    two share one worktree; omitted, QE sits in the main checkout's qa/.
    """
    label = f"{pfx}_QE"
    name = naming.qe_name(pfx)
    qa = qa_setup(repo, pfx, qa_dir)
    w = _ws(label, repo)
    if w and w.get("agent_status") in _STANDING_STATES:
        print(f"• {label} already up ({w.get('agent_status')}) in {w['workspace_id']}")
        return True
    pane = _pane_of(w["workspace_id"]) if w else herdr.workspace_create(qa, label)
    if not pane:
        print(f"  ! could not resolve a pane for {label}")
        return False
    startup.claude_trust(qa)
    _stamp_role(pane.split(":")[0], "qe")            # QE planning gate (standing QE too)
    if startup.start_worker(name, pane, naming.tier_model("opus"),
                            settings_file=_hook_settings_file(), skip_permissions=True):
        print(f"  started {name} (adversarial QE, Opus, rooted in qa/)")
        return True
    print(f"  ! {name} failed to start — inspect: herdr pane read {pane}")
    return False


# --- teams -------------------------------------------------------------------
_ROLE_TEMPLATE = {"dev": "developer", "review": "reviewer", "pm": "pm", "sre": "sre"}

# The SRE is a watcher, not task-driven: it self-starts on spawn and self-paces its
# own next check (in-agent self-wake via /loop — no external cron, so it is torn
# down with the agent). ensure_team delivers this once the SRE is interactive.
_SRE_KICKOFF = (
    "/loop Begin production monitoring now, per your SRE role. Read "
    "docs/observability.md, do one baseline production check, record it in "
    "docs/PRODUCTION-STATUS.md, and report to the Dev ONLY if something is wrong "
    "(stay silent when healthy). Then self-pace: choose your next interval by "
    "judgement (~daily by default, tighter after a new feature or incident) and "
    "re-arm your own wake, doing the real check only when the interval has actually "
    "elapsed. Do not create an external cron; do not change production."
)


def _link_env(repo: str, dest_dir: str) -> None:
    """Symlink the main checkout's .env into a member worktree so it can reach the
    same services (prod DB / creds) the deployed system uses. Best-effort; .env is
    gitignored so it is never shared across worktrees on its own, and never committed."""
    try:
        src = Path(repo) / ".env"
        dst = Path(dest_dir) / ".env"
        if src.exists() and not dst.exists():
            dst.symlink_to(src.resolve())
    except OSError:
        pass


def _team_context(repo: str, pfx: str, mode: str, tk: str, branch: str,
                  base: str, roles: list[str]) -> str:
    """A short orientation block appended to every member's prompt: who the
    teammates are (herdr agent names), the own-folder/commit-to-trigger workflow,
    and the topology. This is how the role templates (written for the standing
    model) learn they are in a self-contained team with no TL."""
    lc = pfx.lower()
    roster = ", ".join(f"{r}=`{naming.member_name(lc, tk, r)}`" for r in roles)
    topo = ("Dev↔QE, Dev↔Reviewer" + (", PM↔all" if "pm" in roles else "")
            + (", SRE→Dev" if "sre" in roles else ""))
    return (
        f"\n\n## Your team (`{tk}`)\n"
        f"You are the **{{ROLE}}** on team `{tk}` (mode {mode}) in {repo}. "
        f"**Each member works in its own folder** (its own git worktree of this repo), "
        f"so nobody sees anyone else's unsaved work. The Dev owns branch `{branch}`.\n"
        f"- **Dev:** commit to `{branch}` when a change is ready — never expose incomplete work. "
        f"That commit is the signal for review and QE.\n"
        f"- **Reviewer & QE:** act only on **committed** work, never the Dev's uncommitted scratch. "
        f"You see the Dev's commits instantly via shared git history — no push needed "
        f"(`git diff {base}...{branch}` for the review; QE tests the committed/deployed system).\n"
        f"- **PM** (if present): coordinates only; needs no code — generally just a web browser.\n"
        f"- **SRE** (if present): watches **production** after the Dev hands a feature off; "
        f"observes with tooling and reports to the Dev only on issues (no alerting). "
        f"Self-paced; it needs no committed-work signal from the Dev.\n"
        f"Teammates (herdr agent names): {roster}.\n"
        f"Topology: {topo}. There is **no TL** — report to Eric. "
        f"Message a teammate with `herdr agent prompt <name> \"...\"`.\n"
    )


def render_member(role: str, repo: str, pfx: str, tk: str, ctx: str) -> str:
    """Render a member's role template + the team-context block to a per-team
    rendered file, returned for --append-system-prompt-file."""
    src = _fill(_common() + "\n\n" + (ROLES_DIR / f"{_ROLE_TEMPLATE[naming.base_role(role)]}.md").read_text(), repo, pfx)
    RENDERED_DIR.mkdir(parents=True, exist_ok=True)
    out = RENDERED_DIR / f"{pfx}-{tk}-{role}.md"
    out.write_text(src + ctx.replace("{ROLE}", role))
    return str(out)


def _rm_empty_worktrees_dir(repo: str) -> None:
    """Drop the in-tree worktrees/ shell when it's empty (last team gone, or a failed
    create rolled back)."""
    wt_dir = Path(repo) / "worktrees"
    try:
        if wt_dir.is_dir() and not any(wt_dir.iterdir()):
            wt_dir.rmdir()
    except OSError:
        pass


def _prune_member_branches(repo: str, pfx: str, tk: str, base: str | None = None) -> None:
    """Delete dangling member branches for team `tk` — residue from a half-created or
    partially-removed team. Skips a branch still checked out in a worktree, or one that
    carries commits beyond base (the data-loss guard — never destroy committed work)."""
    lc = pfx.lower()
    base = base or gitutil.base_branch(repo)
    checked_out = {wt.get("branch") for wt in herdr.worktrees(repo) if wt.get("branch")}
    for role in ("dev", "qe", "review", "pm", "sre"):
        br = naming.member_branch(lc, tk, role)
        if br in checked_out or not gitutil.branch_exists(repo, br):
            continue
        if gitutil.branch_has_work(repo, base, br):
            continue
        subprocess.run(["git", "-C", repo, "branch", "-D", br], capture_output=True, text=True)


def _create_member(repo: str, pfx: str, lc: str, tk: str, base: str, ctx: str,
                   dev_tier: str, role: str) -> dict:
    """Create one team member on its own worktree and start its agent; returns the
    member dict. Raises on any failure — ensure_team rolls back what was built."""
    aname = naming.member_name(lc, tk, role)
    model = naming.role_model(role, dev_tier)
    label = naming.member_label(pfx, tk, role)
    mbranch = naming.member_branch(lc, tk, role)
    wt_path = str(Path(repo) / "worktrees" / naming.member_subdir(tk, role))
    br = naming.base_role(role)                # 'dev2'->'dev', 'qe2'->'qe': drives behaviour
    # Reuse a live member already holding this path (AGE-203 partial-live restore):
    # recreating its worktree would abort on the existing path.
    bound = _bound_ws(repo, wt_path)
    if bound:
        print(f"  reusing live {role} [{label}] in {bound.get('workspace_id')}")
        return {"role": role, "name": aname, "label": label,
                "ws": bound.get("workspace_id"), "branch": mbranch,
                "path": wt_path, "ready": True, "reused": True}
    # A pre-existing FILE at the member path can't become a worktree — give an
    # actionable message instead of leaking herdr's raw worktree_create error.
    if Path(wt_path).exists() and not Path(wt_path).is_dir():
        raise RuntimeError(f"a file exists at {wt_path} — remove it (`rm {wt_path}`) and "
                           f"re-run; the {role} worktree needs that path.")
    # Clear a true orphan worktree/branch from a died-mid-create run (AGE-203); refuse
    # if the branch carries committed work rather than destroy it.
    try:
        if gitutil.clear_stale_worktree(repo, wt_path, mbranch, base):
            print(f"  cleared stale {role} worktree/branch at {wt_path} (orphan from a prior run)")
    except gitutil.WorktreeHasWork as e:
        raise RuntimeError(
            f"won't rebuild {role}: {e}. The worktree at {wt_path} has no live "
            f"herdr member but its branch holds committed work. Merge/keep it, then "
            f"`git -C {repo} worktree remove --force {wt_path} && "
            f"git -C {repo} branch -D {mbranch}` to clear it, and re-run.") from e
    pane = herdr.worktree_create(repo, base, mbranch, label, path=wt_path)
    if not pane:
        raise RuntimeError(f"could not create {role} worktree")
    cwd = str(Path(wt_path) / "qa") if br == "qe" else wt_path
    rolefile = None
    if br == "qe":
        # QE's role is its cwd's CLAUDE.md — build qa/ BEFORE the agent starts, then
        # cd the worktree-root pane into qa/ so Claude loads the qa/ role.
        qa = qa_setup(repo, pfx, qa_dir=cwd)
        cm = Path(qa) / "CLAUDE.md"
        cm.write_text(cm.read_text() + ctx.replace("{ROLE}", role))
        startup.cd_pane(pane, cwd)
    else:
        rolefile = render_member(role, repo, pfx, tk, ctx)
    if br == "sre":
        _link_env(repo, cwd)   # so the SRE can reach the deployed system's services
    startup.claude_trust(cwd)
    settings = None
    member_ws = pane.split(":")[0]
    if br == "qe":                             # QE planning gate: stamp + install hook
        _stamp_role(member_ws, "qe")
        settings = _hook_settings_file()
    ok = startup.start_worker(aname, pane, model, role_file=rolefile,
                              settings_file=settings, skip_permissions=True)
    if br == "dev" and ok:
        startup.await_ready(aname, 120)
    if br == "sre" and ok:
        # The SRE self-starts its monitoring loop (others boot idle). Best-effort: a
        # failed kickoff must not abort an otherwise-created team.
        startup.await_ready(aname, 120)
        try:
            herdr.agent_prompt(aname, _SRE_KICKOFF)
        except herdr.HerdrError:
            print(f"  ! could not kick {aname}'s monitoring loop — prompt it to start")
    print(f"  {'started' if ok else 'FAILED '} {aname}  ({role}, {model}) [{label}]")
    return {"role": role, "name": aname, "label": label, "ws": member_ws,
            "branch": mbranch, "path": wt_path, "ready": ok}


def ensure_team(repo: str, pfx: str, mode: str, dev_tier: str,
                name: str | None = None) -> dict:
    """Create a team: one in-tree herdr worktree PER MEMBER (each nested under the
    repo anchor as its own sidebar line). Idempotent on (mode, name): if the Dev's
    worktree already exists for this repo, no-op.

    Each member works in its own folder, so nobody sees another's unsaved work.
    The Dev owns the team branch; the Reviewer/QE read its COMMITTED work via the
    shared git object store (no push needed). Returns {teamkey, created,
    [branch, members]}.
    """
    if not gitutil.has_commits(repo):
        raise RuntimeError(
            f"{repo} has no commits yet — team worktrees need a base commit to branch "
            f"from. Make an initial commit first (e.g. `git -C {repo} add -A && "
            f"git -C {repo} commit -m init`, or `git -C {repo} commit --allow-empty -m "
            f"init`), then re-run.")
    tk = naming.teamkey(mode, name)
    dev_label = naming.member_label(pfx, tk, "dev")
    existing = _ws(dev_label, repo)
    if existing:
        print(f"• team {tk} already up in {existing['workspace_id']} — no-op")
        return {"teamkey": tk, "created": False}

    roles = naming.mode_roles(mode)
    lc = pfx.lower()
    branch = naming.team_branch(lc, tk)
    base = gitutil.base_branch(repo)
    if gitutil.is_detached_head(repo):
        print(f"⚠ {repo} is at a detached HEAD — the team will branch off the current "
              f"commit; you are not on a branch.")
    wt_root = Path(repo) / "worktrees"
    if wt_root.exists() and not wt_root.is_dir():
        raise RuntimeError(f"{wt_root} exists but is a file — remove it (`rm {wt_root}`) "
                           f"and re-run; the team needs that path as a directory.")

    gitutil.git_exclude(repo, "worktrees/")   # hide the in-tree worktrees (local, uncommitted)
    ctx = _team_context(repo, pfx, mode, tk, branch, base, roles)
    members = []
    try:
        for role in roles:
            members.append(_create_member(repo, pfx, lc, tk, base, ctx, dev_tier, role))
    except Exception:
        # All-or-nothing: never leave a half-created team (especially a live agent)
        # behind under a failed create. Tear down the members THIS call created (keep any
        # pre-existing REUSED ones — we didn't build those), prune the now-dangling member
        # branches (incl. the one the failed member half-created), drop an empty worktrees/.
        for m in members:
            if m.get("reused"):
                continue
            try:
                herdr.worktree_remove(m["ws"])
            except Exception:
                pass
        subprocess.run(["git", "-C", repo, "worktree", "prune"], capture_output=True, text=True)
        _prune_member_branches(repo, pfx, tk, base)
        _rm_empty_worktrees_dir(repo)
        raise
    return {"teamkey": tk, "created": True, "branch": branch, "members": members}


def _team_worktrees(repo: str, pfx: str) -> list[dict]:
    """Every member worktree on `repo`, tagged with (teamkey, role). Each element:
    {tk, role, ws, label, branch, path}. The grouping primitive for teams()/removal."""
    by_ws = {w.get("workspace_id"): w for w in herdr.workspaces()}
    out = []
    for wt in herdr.worktrees(repo):
        if wt.get("is_linked_worktree") is not True:
            continue
        wsid = wt.get("open_workspace_id")
        label = (by_ws.get(wsid) or {}).get("label", "") if wsid else ""
        parsed = naming.parse_member_label(pfx, label)
        if not parsed:
            continue
        tk, role = parsed
        out.append({"tk": tk, "role": role, "ws": wsid, "label": label,
                    "branch": wt.get("branch"), "path": wt.get("path")})
    return out


def teams(repo: str, pfx: str) -> list[dict]:
    """Every team on `repo`, grouped from its per-member worktrees. Each team is
    identified by its teamkey; the Dev worktree carries the team branch.
    Returns [{teamkey, branch, members: [role,...]}]."""
    grouped: dict[str, dict] = {}
    for m in _team_worktrees(repo, pfx):
        g = grouped.setdefault(m["tk"], {"teamkey": m["tk"], "branch": None, "members": []})
        g["members"].append(m["role"])
        if m["role"] == "dev":
            g["branch"] = m["branch"]
    for g in grouped.values():
        g["members"] = sorted(g["members"])
    return sorted(grouped.values(), key=lambda g: g["teamkey"])


def remove_team(repo: str, pfx: str, tk: str) -> list[str]:
    """Tear down every member worktree of team `tk` (Dev + QE + Reviewer + PM) and
    delete their branches. Returns the roles removed. Empty if no such team."""
    removed, branches = [], []
    for m in _team_worktrees(repo, pfx):
        if m["tk"] == tk and m["ws"]:
            _unstamp_role(m["ws"])            # drop the role-state stamp (QE gate)
            herdr.worktree_remove(m["ws"])
            removed.append(m["role"])
            if m.get("branch"):
                branches.append(m["branch"])
    if removed:
        # herdr worktree remove deletes the worktree but NOT its branch — prune the
        # registry then delete the branches, or repeated teams accrue dangling refs.
        subprocess.run(["git", "-C", repo, "worktree", "prune"], capture_output=True, text=True)
        for b in branches:
            subprocess.run(["git", "-C", repo, "branch", "-D", b], capture_output=True, text=True)
        # Also sweep any dangling member branch with no live worktree — residue from a
        # half-created team (a member slot that got a branch but no live agent). Without
        # this, team-rm leaves e.g. <pfx>/dq-qe behind after a partial create.
        _prune_member_branches(repo, pfx, tk, base=None)
        _rm_empty_worktrees_dir(repo)          # drop the empty worktrees/ shell
    return sorted(removed)


def team_of_path(repo: str, pfx: str, path: str) -> str | None:
    """The teamkey whose member worktree contains `path` — so a member running team-add
    from inside its own worktree is placed on its own team. None if not inside one."""
    p = str(Path(path).resolve())
    for m in _team_worktrees(repo, pfx):
        wp = m.get("path")
        if not wp:
            continue
        wp = str(Path(wp).resolve())
        if p == wp or p.startswith(wp + "/"):
            return m["tk"]
    return None


def _announce_member(repo: str, pfx: str, tk: str, m: dict, prior_roles: list[str]) -> None:
    """Tell the existing members a teammate joined (their own prompts still list the old
    roster, so a note keeps them coordinating). Best-effort."""
    lc = pfx.lower()
    note = (f"[team-add] A new teammate joined team {tk}: {m['name']} (role {m['role']}), "
            f"with a clean context. Loop it in as needed.")
    for r in prior_roles:
        try:
            herdr.agent_prompt(naming.member_name(lc, tk, r), note)
        except herdr.HerdrError:
            pass


def add_member(repo: str, pfx: str, tk: str, base: str, dev_tier: str) -> dict:
    """Add a fresh (clean-context) member of base role `base` to the EXISTING team `tk`.
    A duplicate of a role already present gets a numbered role (dev -> dev2); a role the
    team lacks is added bare. The new agent starts with no prior context; existing members
    are notified it joined. Returns the member dict."""
    team = next((t for t in teams(repo, pfx) if t["teamkey"] == tk), None)
    if not team:
        raise RuntimeError(f"no team '{tk}' for {pfx} in {repo} — see team-ls.")
    prior_roles = team["members"]                           # current role strings
    role = naming.next_member_role(prior_roles, base)       # dev -> dev2 (or bare base)
    all_roles = prior_roles + [role]
    branch = naming.team_branch(pfx.lower(), tk)
    base_br = gitutil.base_branch(repo)
    gitutil.git_exclude(repo, "worktrees/")
    mode_disp = "+".join(sorted({naming.base_role(r) for r in all_roles}))
    ctx = _team_context(repo, pfx, mode_disp, tk, branch, base_br, all_roles)
    try:
        m = _create_member(repo, pfx, pfx.lower(), tk, base_br, ctx, dev_tier, role)
    except Exception:
        # roll back just this member's residue (a branch it half-created), like ensure_team
        subprocess.run(["git", "-C", repo, "worktree", "prune"], capture_output=True, text=True)
        mb = naming.member_branch(pfx.lower(), tk, role)
        if gitutil.branch_exists(repo, mb) and not gitutil.branch_has_work(repo, base_br, mb):
            subprocess.run(["git", "-C", repo, "branch", "-D", mb], capture_output=True, text=True)
        _rm_empty_worktrees_dir(repo)
        raise
    _announce_member(repo, pfx, tk, m, prior_roles)
    return m


def spawn_worker(repo: str, pfx: str, tier: str, task: str | None = None,
                 ticket: str | None = None) -> dict:
    """Create a fresh worktree + start a developer worker on it. Delivers a task
    and arms a backstop only if a task is given (an idle boot has nothing to
    watch). Returns {name, label, branch, model, ready, path}. (Pool path — the
    deferred shared-layer model; teams use ensure_team.)"""
    word = naming.tier_word(tier)
    model = naming.tier_model(tier)
    labels = [w.get("label", "") for w in herdr.workspaces()]
    branches = [w.get("branch", "") for w in herdr.worktrees(repo)]
    wid = naming.next_worker_id(labels, pfx, word, branches)
    label = naming.worker_label(pfx, word, wid)
    name = naming.worker_name(pfx, tier, wid)
    branch = naming.branch_name(pfx.lower(), tier, wid, ticket)
    base = gitutil.base_branch(repo)

    pane = herdr.worktree_create(repo, base, branch, label)
    if not pane:
        raise RuntimeError("could not read new pane id from worktree create")
    ws = pane.split(":")[0]
    path = next((w["path"] for w in herdr.worktrees(repo)
                 if w.get("open_workspace_id") == ws), None)
    if path:
        startup.claude_trust(path)
    rolefile = render_role("developer", repo, pfx)
    ready = startup.start_worker(name, pane, model, role_file=rolefile, skip_permissions=True)
    if ready:
        startup.await_ready(name, 120)
    if task:
        herdr.agent_prompt(name, task)
        backstop(name, naming.tl_name(pfx))
    return {"name": name, "label": label, "branch": branch, "model": model,
            "ready": ready, "path": path}


_REUSE_PREAMBLE = (
    "Fresh task on a reused worktree. Before doing anything, run `git status` and "
    "confirm you are on a clean worktree at the latest {base} (branch {branch}); if "
    "not, stop and tell the Tech Lead. Ignore any prior task context.\n\n{task}"
)


def reuse_or_spawn(repo: str, pfx: str, tier: str, task: str,
                   ticket: str | None = None, force_new: bool = False) -> dict:
    """team-task core: hand `task` to an idle same-tier worker if one is free
    (resetting its worktree first), else spawn a new one."""
    word = naming.tier_word(tier)
    if not force_new:
        hit = pool.find_idle_worker(repo, pfx, word)
        if hit:
            base = gitutil.base_branch(repo)
            branch = naming.branch_name(pfx.lower(), tier, hit["id"], ticket)
            gitutil.clean_worktree(hit["path"], base, branch)
            startup.await_ready(hit["name"], 30)
            herdr.agent_prompt(hit["name"],
                               _REUSE_PREAMBLE.format(base=base, branch=branch, task=task))
            backstop(hit["name"], naming.tl_name(pfx))
            return {"name": hit["name"], "reused": True, "branch": branch, "path": hit["path"]}
    res = spawn_worker(repo, pfx, tier, task, ticket)
    res["reused"] = False
    return res

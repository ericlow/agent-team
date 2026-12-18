"""Orchestration: render roles, ensure standing agents + QE, spawn/reuse workers.

State-mutating commands over herdr/git (vs pool.py's read-only queries). The
spawn/retry/await-ready/trust mechanics live in startup.py; this module wires
them into the roster/worker operations the CLI exposes.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from . import gitutil, herdr, naming, pool, startup

_ROOT = Path(__file__).resolve().parent.parent
ROLES_DIR = _ROOT / "roles"
RENDERED_DIR = _ROOT / ".rendered"

_STANDING_STATES = {"idle", "working", "blocked", "done"}


def _fill(text: str, repo: str, pfx: str) -> str:
    lc = pfx.lower()
    return (text.replace("{{REPO}}", repo).replace("{{PREFIX}}", pfx)
                .replace("{{PREFIX_LC}}", lc)
                .replace("{{PM}}", f"{lc}-pm").replace("{{TL}}", f"{lc}-tl"))


def render_role(role: str, repo: str, pfx: str) -> str:
    """Fill a roles/<role>.md template and write it under .rendered/. Mirrors
    hh_render_role. Returns the rendered path."""
    src = (ROLES_DIR / f"{role}.md").read_text()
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
    (qa / "CLAUDE.md").write_text(_fill((ROLES_DIR / "qe.md").read_text(), str(qa.parent), pfx))
    env = qa / ".env"
    src = Path(repo) / ".env"
    if not env.exists() and src.exists():
        try:
            # absolute: a fresh worktree's qa/ has no ../.env of its own, so
            # point back at the main checkout's .env for DB creds.
            env.symlink_to(src.resolve())
        except OSError:
            pass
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
    if startup.start_worker(name, pane, naming.tier_model("sonnet"), skip_permissions=True):
        print(f"  started {name} (adversarial QE, Sonnet, rooted in qa/)")
        return True
    print(f"  ! {name} failed to start — inspect: herdr pane read {pane}")
    return False


def spawn_worker(repo: str, pfx: str, tier: str, task: str | None = None,
                 ticket: str | None = None) -> dict:
    """Create a fresh worktree + start a developer worker on it. Delivers a task
    and arms a backstop only if a task is given (an idle boot has nothing to
    watch). Returns {name, label, branch, model, ready}."""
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

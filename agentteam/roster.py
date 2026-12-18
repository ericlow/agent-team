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


def qa_setup(repo: str, pfx: str) -> str:
    """Render roles/qe.md into <repo>/qa/CLAUDE.md and symlink .env. Returns qa/."""
    qa = Path(repo) / "qa"
    qa.mkdir(exist_ok=True)
    (qa / "CLAUDE.md").write_text(_fill((ROLES_DIR / "qe.md").read_text(), repo, pfx))
    env = qa / ".env"
    if not env.exists() and (Path(repo) / ".env").exists():
        try:
            env.symlink_to("../.env")
        except OSError:
            pass
    return str(qa)


def _ws(label: str) -> dict | None:
    return next((w for w in herdr.workspaces() if w.get("label") == label), None)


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
    w = _ws(label)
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


def ensure_qe(repo: str, pfx: str) -> bool:
    """Ensure the adversarial QE is up, rooted in <repo>/qa/. Idempotent."""
    label = f"{pfx}_QE"
    name = naming.qe_name(pfx)
    qa = qa_setup(repo, pfx)
    w = _ws(label)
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
    return {"name": name, "label": label, "branch": branch, "model": model, "ready": ready}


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

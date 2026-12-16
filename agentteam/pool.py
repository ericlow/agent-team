"""Worker-pool queries: tier-aware idle-worker selection + availability summary.

Read-only logic over herdr/git state (no mutation) — the seam the foil said
pays off in tests. The cross-reference against `herdr worktree list --cwd <repo>`
is load-bearing: it ensures two repos sharing a 2-letter prefix never hand each
other's workers out.
"""

from __future__ import annotations

from . import herdr, naming

_TIER_WORDS = ("Opus", "Sonnet", "Haiku")


def _worktree_paths(repo: str) -> dict[str, str]:
    """workspace_id -> on-disk path, for every worktree belonging to `repo`."""
    return {
        w["open_workspace_id"]: w["path"]
        for w in herdr.worktrees(repo)
        if w.get("open_workspace_id") and w.get("path")
    }


def find_idle_worker(repo: str, pfx: str, word: str) -> dict | None:
    """An idle, interactive-ready worker of tier `word` whose worktree belongs to
    `repo`, or None. Returns {name, ws, pane, path, id}."""
    paths = _worktree_paths(repo)
    agents_by_ws = {a.get("workspace_id"): a for a in herdr.agents()}
    lp = naming.worker_label_prefix(pfx, word)
    for w in herdr.workspaces():
        label = w.get("label", "")
        if not label.startswith(lp):
            continue
        ws = w.get("workspace_id")
        path = paths.get(ws)
        if not path:  # not a worktree of this repo
            continue
        a = agents_by_ws.get(ws)
        if not a or a.get("agent_status") != "idle" or not a.get("interactive_ready"):
            continue
        return {"name": a.get("name"), "ws": ws, "pane": a.get("pane_id"),
                "path": path, "id": label[len(lp):]}
    return None


def pool_lines(repo: str, pfx: str) -> list[tuple[str, str | None, bool | None, str | None]]:
    """(word, status, ready, name) for every worker whose worktree is in `repo`."""
    paths = _worktree_paths(repo)
    agents_by_ws = {a.get("workspace_id"): a for a in herdr.agents()}
    seg = f"{pfx}_dev-"
    out = []
    for w in herdr.workspaces():
        label = w.get("label", "")
        if not label.startswith(seg):
            continue
        ws = w.get("workspace_id")
        if ws not in paths:
            continue
        word = label[len(seg):].split("-")[0]
        a = agents_by_ws.get(ws, {})
        out.append((word, a.get("agent_status"), a.get("interactive_ready"), a.get("name")))
    return out


def summary(repo: str, pfx: str) -> list[tuple[str, int, int]]:
    """(word, free, busy) per tier. free = idle + interactive_ready."""
    lines = pool_lines(repo, pfx)
    res = []
    for word in _TIER_WORDS:
        free = sum(1 for w, s, r, _ in lines if w == word and s == "idle" and r)
        busy = sum(1 for w, s, r, _ in lines if w == word and not (s == "idle" and r))
        res.append((word, free, busy))
    return res

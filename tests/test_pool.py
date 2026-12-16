"""Tests for tier-aware pool selection against a faked herdr — the regression
value the foil explicitly endorsed (tier matching + the cwd cross-reference)."""

import pytest

from agentteam import herdr, pool

REPO = "/Users/eric/projects/Health-Insurance-News-Agent"

# Two tiers, mixed states; plus a same-prefix worker whose worktree is NOT in
# this repo (must be ignored — the prefix-collision guard).
WORKSPACES = [
    {"label": "HE_PM", "workspace_id": "w1"},
    {"label": "HE_dev-Sonnet-1", "workspace_id": "w10"},   # busy
    {"label": "HE_dev-Sonnet-2", "workspace_id": "w11"},   # idle+ready  <- pick
    {"label": "HE_dev-Opus-1", "workspace_id": "w12"},     # idle+ready (opus)
    {"label": "HE_dev-Sonnet-9", "workspace_id": "w99"},   # idle but NOT in repo worktrees
]
AGENTS = [
    {"name": "he-sonnet-1", "workspace_id": "w10", "agent_status": "working", "interactive_ready": True, "pane_id": "w10:p1"},
    {"name": "he-sonnet-2", "workspace_id": "w11", "agent_status": "idle", "interactive_ready": True, "pane_id": "w11:p1"},
    {"name": "he-opus-1", "workspace_id": "w12", "agent_status": "idle", "interactive_ready": True, "pane_id": "w12:p1"},
    {"name": "he-sonnet-9", "workspace_id": "w99", "agent_status": "idle", "interactive_ready": True, "pane_id": "w99:p1"},
]
WORKTREES = [  # w99 deliberately absent — it belongs to a different repo
    {"open_workspace_id": "w10", "path": "/wt/he-sonnet-1"},
    {"open_workspace_id": "w11", "path": "/wt/he-sonnet-2"},
    {"open_workspace_id": "w12", "path": "/wt/he-opus-1"},
]


@pytest.fixture(autouse=True)
def fake_herdr(monkeypatch):
    monkeypatch.setattr(herdr, "workspaces", lambda: WORKSPACES)
    monkeypatch.setattr(herdr, "agents", lambda: AGENTS)
    monkeypatch.setattr(herdr, "worktrees", lambda cwd: WORKTREES)


def test_find_idle_picks_same_tier_idle_ready():
    got = pool.find_idle_worker(REPO, "HE", "Sonnet")
    assert got["name"] == "he-sonnet-2"
    assert got["pane"] == "w11:p1"
    assert got["id"] == "2"


def test_find_idle_is_tier_aware():
    # Only a busy Sonnet-1 and the out-of-repo Sonnet-9 besides Sonnet-2;
    # an idle Opus worker must NOT satisfy a Sonnet request.
    assert pool.find_idle_worker(REPO, "HE", "Opus")["name"] == "he-opus-1"
    assert pool.find_idle_worker(REPO, "HE", "Haiku") is None


def test_find_idle_ignores_workers_not_in_this_repo():
    # he-sonnet-9 is idle+ready but its workspace isn't among this repo's
    # worktrees → must be skipped (prefix-collision guard).
    got = pool.find_idle_worker(REPO, "HE", "Sonnet")
    assert got["name"] != "he-sonnet-9"


def test_summary_counts_free_vs_busy():
    s = dict((w, (free, busy)) for w, free, busy in pool.summary(REPO, "HE"))
    assert s["Sonnet"] == (1, 1)   # sonnet-2 free, sonnet-1 busy (sonnet-9 excluded)
    assert s["Opus"] == (1, 0)
    assert s["Haiku"] == (0, 0)

"""Team tests: pure naming (always) + a real-herdr acceptance test (no agents).

The acceptance test is the regression guard the spec calls for: it drives REAL
herdr against a throwaway repo but stubs agent startup, so it checks the node
structure / idempotency / teardown a faked herdr can't — without the cost of
booting Claude. It skips when the herdr server isn't running (e.g. plain CI).
"""

from __future__ import annotations

import os
import subprocess

import pytest

from agentteam import herdr, naming, roster, startup


# --- pure naming -------------------------------------------------------------
def test_teamkey_default_and_named():
    assert naming.teamkey("dev+qe") == "dq"
    assert naming.teamkey("dev+qe", "default") == "dq"
    assert naming.teamkey("dev+qe", "foo") == "dq-foo"
    assert naming.teamkey("dev+qe+pm") == "dqp"
    assert naming.teamkey("dev+qe+pm", "bar") == "dqp-bar"


def test_mode_roles_reviewer_always_present():
    assert naming.mode_roles("dev+qe") == ["dev", "qe", "review"]
    assert naming.mode_roles("dev+qe+pm") == ["dev", "qe", "review", "pm"]


def test_role_model_dev_is_tier_rest_opus():
    assert naming.role_model("dev", "sonnet") == "claude-sonnet-4-6"
    assert naming.role_model("dev", "haiku") == "claude-haiku-4-5-20251001"
    assert naming.role_model("qe", "sonnet") == "claude-opus-4-8"
    assert naming.role_model("review", "haiku") == "claude-opus-4-8"
    assert naming.role_model("pm", "sonnet") == "claude-opus-4-8"


def test_team_label_branch_member():
    assert naming.team_label("AG", "dq") == "AG_dq"
    assert naming.team_branch("ag", "dq") == "ag/dq"
    assert naming.team_branch("ag", "dq-foo") == "ag/dq-foo"
    assert naming.member_name("ag", "dq", "dev") == "ag-dq-dev"
    assert naming.member_name("ag", "dqp", "pm") == "ag-dqp-pm"


def test_is_mode():
    assert naming.is_mode("dev+qe")
    assert naming.is_mode("dev+qe+pm")
    assert not naming.is_mode("dev")


# --- acceptance (real herdr, no agents) --------------------------------------
def _git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True,
                   capture_output=True, text=True)


@pytest.mark.skipif(not herdr.server_running(), reason="herdr server not running")
def test_team_create_idempotent_teardown(monkeypatch, tmp_path):
    # No Claude agents: stub startup so only the herdr/git structure is built.
    monkeypatch.setattr(startup, "start_worker", lambda *a, **k: True)
    monkeypatch.setattr(startup, "await_ready", lambda *a, **k: True)
    monkeypatch.setattr(startup, "claude_trust", lambda *a, **k: None)

    repo = str(tmp_path / "accrepo")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")

    pfx = roster.resolve_prefix(repo)
    label = naming.team_label(pfx, "dq")
    try:
        res = roster.ensure_team(repo, pfx, "dev+qe", "sonnet")
        assert res["created"] is True
        assert res["teamkey"] == "dq"

        # worktree is IN-TREE
        assert os.path.isdir(os.path.join(repo, "worktrees", "dq"))
        # QE's qa/ exists (co-located in the team worktree)
        assert os.path.isfile(os.path.join(repo, "worktrees", "dq", "qa", "CLAUDE.md"))
        # in-tree worktree hidden via LOCAL exclude (not committed .gitignore)
        excl = os.path.join(repo, ".git", "info", "exclude")
        assert "worktrees/" in open(excl).read()
        assert not os.path.exists(os.path.join(repo, ".gitignore"))

        # team node exists with one tab per member (dev+qe+review = 3)
        w = roster._ws(label, repo)
        assert w is not None
        assert w.get("tab_count") == 3

        # idempotent: re-run is a no-op, still exactly one team node
        res2 = roster.ensure_team(repo, pfx, "dev+qe", "sonnet")
        assert res2["created"] is False
        assert sum(1 for x in herdr.workspaces() if x.get("label") == label) == 1

        # teardown removes the worktree + node
        herdr.worktree_remove(w["workspace_id"])
        assert roster._ws(label, repo) is None
        assert not os.path.isdir(os.path.join(repo, "worktrees", "dq"))
    finally:
        # belt-and-suspenders: drop any workspace still tied to this repo
        rr = os.path.realpath(repo)
        for x in herdr.workspaces():
            wt = x.get("worktree") or {}
            root = wt.get("repo_root") or wt.get("checkout_path") or ""
            if root and os.path.realpath(root) == rr:
                herdr.worktree_remove(x["workspace_id"])
                herdr.workspace_close(x["workspace_id"])

"""resolve_prefix: two repos sharing a 2-letter prefix must get distinct,
stable prefixes, since herdr agent names (zq-qe, zq-pm, ...) are global.
Faked herdr state (agents + worktrees); no server needed."""

import pytest

from agentteam import herdr, roster

A = "/repo/zebra"    # prefix ZE
B = "/repo/zenith"   # prefix ZE — collides


@pytest.fixture(autouse=True)
def no_worktrees(monkeypatch):
    # repo "owns" only its root here; agent cwd under the root marks ownership.
    monkeypatch.setattr(herdr, "worktrees", lambda cwd: [])


def _agents(monkeypatch, *agents):
    monkeypatch.setattr(herdr, "agents", lambda: list(agents))


def test_base_prefix_when_nothing_running(monkeypatch):
    _agents(monkeypatch)
    assert roster.resolve_prefix(A) == "ZE"


def test_second_repo_bumps_to_ze2(monkeypatch):
    # A already owns ZE → B (a different repo) must not collide on it.
    _agents(monkeypatch, {"name": "ze-qe", "cwd": "/repo/zebra/qa"})
    assert roster.resolve_prefix(A) == "ZE"      # A keeps its own
    assert roster.resolve_prefix(B) == "ZE2"     # B bumps


def test_owner_is_stable_even_when_base_frees_up(monkeypatch):
    # B owns ZE2; A's ZE is gone. B must stay ZE2, not migrate to the free ZE.
    _agents(monkeypatch, {"name": "ze2-sonnet-1", "cwd": "/repo/zenith/.wt/x"})
    # (no agent under bare ZE → ZE is 'free')
    monkeypatch.setattr(herdr, "worktrees",
                        lambda cwd: [{"open_workspace_id": "w", "path": "/repo/zenith/.wt/x"}]
                        if cwd == B else [])
    assert roster.resolve_prefix(B) == "ZE2"


def test_third_repo_skips_taken_variants(monkeypatch):
    C = "/repo/zephyr"   # also ZE
    _agents(monkeypatch,
            {"name": "ze-qe", "cwd": "/repo/zebra/qa"},     # ZE taken by A
            {"name": "ze2-qe", "cwd": "/repo/zenith/qa"})   # ZE2 taken by B
    assert roster.resolve_prefix(C) == "ZE3"

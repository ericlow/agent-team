"""Tests for the startup state machine — control flow only.

Per the foil: a fake can't reproduce the real timing/seam bugs, but it *can*
verify the control flow those bugs' fixes depend on — "retry N times on
failure", "stop polling once ready", "answer the bypass prompt when seen". That
is what these pin. Real spawn-race coverage is the live E2E smoke, not here.
"""

import json

import pytest

from agentteam import herdr, startup


def test_start_worker_retries_then_succeeds(monkeypatch):
    calls = {"n": 0}

    def fake_start(*a, **k):
        calls["n"] += 1
        if calls["n"] < 3:
            raise herdr.HerdrError(["agent", "start"], 1, "pane not ready")

    monkeypatch.setattr(herdr, "agent_start", fake_start)
    assert startup.start_worker("w", "p", "m", sleep=lambda _: None) is True
    assert calls["n"] == 3  # failed twice, succeeded on the 3rd


def test_start_worker_gives_up_after_attempts(monkeypatch):
    calls = {"n": 0}

    def always_fail(*a, **k):
        calls["n"] += 1
        raise herdr.HerdrError(["agent", "start"], 1, "nope")

    monkeypatch.setattr(herdr, "agent_start", always_fail)
    assert startup.start_worker("w", "p", "m", attempts=3, sleep=lambda _: None) is False
    assert calls["n"] == 3


def test_await_ready_stops_once_ready(monkeypatch):
    seq = [None, {"interactive_ready": False}, {"interactive_ready": True}]
    polls = {"n": 0}

    def fake_agent(name):
        i = min(polls["n"], len(seq) - 1)
        polls["n"] += 1
        return seq[i]

    monkeypatch.setattr(herdr, "agent_by_name", fake_agent)
    monkeypatch.setattr(herdr, "agent_read", lambda name: "")
    assert startup.await_ready("w", grace_s=10, sleep=lambda _: None) is True
    assert polls["n"] == 3  # stopped as soon as ready, didn't burn all 10


def test_await_ready_answers_bypass_prompt(monkeypatch):
    sent = []
    monkeypatch.setattr(herdr, "agent_by_name", lambda name: {"interactive_ready": False})
    monkeypatch.setattr(herdr, "agent_read", lambda name: "⏵⏵ Bypass Permissions mode\n1. No  2. Yes, I accept")
    monkeypatch.setattr(herdr, "agent_send_keys", lambda name, *keys: sent.extend(keys))
    assert startup.await_ready("w", grace_s=1, sleep=lambda _: None) is False
    assert sent == ["2", "Enter"]  # pressed accept


def test_claude_trust_seeds_flag(monkeypatch, tmp_path):
    home = tmp_path
    cfg = home / ".claude.json"
    cfg.write_text(json.dumps({"projects": {"/other": {"hasTrustDialogAccepted": True}}}))
    monkeypatch.setattr(startup.Path, "home", staticmethod(lambda: home))
    startup.claude_trust("/Users/eric/.herdr/worktrees/demo")
    data = json.loads(cfg.read_text())
    assert data["projects"]["/Users/eric/.herdr/worktrees/demo"]["hasTrustDialogAccepted"] is True
    assert data["projects"]["/other"]["hasTrustDialogAccepted"] is True  # preserved


def test_claude_trust_noop_without_config(monkeypatch, tmp_path):
    monkeypatch.setattr(startup.Path, "home", staticmethod(lambda: tmp_path))
    startup.claude_trust("/x")  # no ~/.claude.json → must not raise

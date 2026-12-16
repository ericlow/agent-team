"""Tests for the herdr choke point — proving the bug-class kill and the fake seam.

We fake `subprocess.run` so these run with no live herdr. This is exactly the
boundary the design foil endorsed: real value for parse/raise control flow and
response-shape handling; it does NOT claim to cover timing/seam bugs (those need
the live E2E smoke).
"""

import json
import subprocess

import pytest

from agentteam import herdr


class _FakeProc:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def _patch(monkeypatch, **kw):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _FakeProc(**kw))


def test_run_parses_json(monkeypatch):
    _patch(monkeypatch, stdout='{"result": {"ok": true}}')
    assert herdr.run("anything") == {"result": {"ok": True}}


def test_run_empty_stdout_is_empty_dict(monkeypatch):
    _patch(monkeypatch, stdout="")
    assert herdr.run("x") == {}


def test_run_raises_on_nonzero(monkeypatch):
    _patch(monkeypatch, stdout="", stderr="boom", returncode=1)
    with pytest.raises(herdr.HerdrError) as ei:
        herdr.run("agent", "start", "x")
    assert ei.value.returncode == 1
    assert "boom" in str(ei.value)


def test_run_check_false_swallows_error(monkeypatch):
    _patch(monkeypatch, stdout="", returncode=1)
    assert herdr.run("x", check=False) == {}


def test_server_running_matches_text(monkeypatch):
    _patch(monkeypatch, stdout="status: running\nversion: 0.9.0\n")
    assert herdr.server_running() is True


def test_server_running_false_when_down(monkeypatch):
    _patch(monkeypatch, stdout="status: stopped\n", returncode=0)
    assert herdr.server_running() is False


def test_server_running_false_on_error(monkeypatch):
    _patch(monkeypatch, stdout="", stderr="no server", returncode=1)
    assert herdr.server_running() is False


def test_queries_unwrap_result(monkeypatch):
    _patch(monkeypatch, stdout=json.dumps(
        {"result": {"workspaces": [{"label": "HE_PM"}, {"label": "HE_QE"}]}}))
    labels = [w["label"] for w in herdr.workspaces()]
    assert labels == ["HE_PM", "HE_QE"]


def test_queries_tolerate_missing_result(monkeypatch):
    _patch(monkeypatch, stdout="{}")
    assert herdr.agents() == []


@pytest.mark.parametrize("payload,expected", [
    ({"result": {"root_pane": {"pane_id": "w1:p1"}}}, "w1:p1"),
    ({"result": {"root_pane": "w2:p1"}}, "w2:p1"),
    ({"result": {"pane": {"pane_id": "w3:p1"}}}, "w3:p1"),
    ({"result": {"pane": "w4:p1"}}, "w4:p1"),
    ({"result": {}}, ""),
])
def test_extract_pane_shape_variants(payload, expected):
    assert herdr.extract_pane(payload) == expected

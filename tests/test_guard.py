"""team-guard hook tests — the QE planning gate (bash + jq, so skipped if absent).

Drives bin/team-guard with crafted PreToolUse JSON, pointing the role-state dir at a
tmp path via AGENT_TEAM_ROLE_DIR. "deny" in stdout = the tool was blocked.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parent.parent / "bin" / "team-guard"
HAVE = bool(shutil.which("jq") and shutil.which("bash") and shutil.which("python3"))


def _denied(role_dir, ws, payload) -> bool:
    env = {**os.environ, "HERDR_WORKSPACE_ID": ws, "AGENT_TEAM_ROLE_DIR": str(role_dir)}
    p = subprocess.run(["bash", str(GUARD)], input=json.dumps(payload),
                       text=True, capture_output=True, env=env)
    return '"deny"' in p.stdout


@pytest.mark.skipif(not HAVE, reason="needs bash + jq")
def test_qe_plan_gate(tmp_path):
    roles = tmp_path / "roles"
    roles.mkdir()
    (roles / "W1").write_text("qe")
    qa = tmp_path / "qa"
    qa.mkdir()
    bash = lambda c: {"tool_name": "Bash", "cwd": str(qa), "tool_input": {"command": c}}
    edit = lambda f: {"tool_name": "Edit", "cwd": str(qa), "tool_input": {"file_path": f}}
    D = lambda p: _denied(roles, "W1", p)

    # no plan yet: reads/inspection + messaging allowed; running/changing blocked
    assert D(bash("team-dev-qe --name x")) is True          # runs the product -> blocked
    assert D(bash("herdr worktree create --branch x")) is True
    assert D(bash("echo x > /tmp/y")) is True               # redirect -> blocked (fails safe)
    assert D(bash("git status")) is False                   # read -> allowed
    assert D(bash("herdr worktree list")) is False          # inspect -> allowed
    assert D(bash("herdr agent prompt ag-dq-dev hi")) is False  # message teammate -> allowed
    assert D(edit("/etc/passwd")) is True                   # edit source -> blocked
    assert D(edit(str(qa / "SCENARIOS.md"))) is False       # write under qa/ -> allowed
    assert D(edit(str(qa / "reports" / "r.md"))) is False    # subdir of qa/ -> allowed
    # write-boundary must canonicalize, not substring-match "/qa/" (QE blocker 2026-12-21)
    assert D(edit("/tmp/qa/evil")) is True                   # a different /qa/ dir -> blocked
    assert D(edit(str(qa / ".." / "bin" / "evil"))) is True  # qa/../ escape -> blocked

    # unfilled template (commented example rows) keeps the gate shut
    (qa / "SCENARIOS.md").write_text("# 1. P0 | example | example\n# must cover...\n")
    assert D(bash("team-dev-qe --name x")) is True

    # a real plan (>=3 numbered cases) unlocks running
    (qa / "SCENARIOS.md").write_text("1. P0 | a | b\n2. P1 | c | d\n3. P2 | e | f\n")
    assert D(bash("team-dev-qe --name x")) is False


@pytest.mark.skipif(not HAVE, reason="needs bash + jq")
def test_unstamped_workspace_allows_everything(tmp_path):
    roles = tmp_path / "roles"
    roles.mkdir()
    # no role file for this workspace -> not a team agent -> allow (even a scary command)
    assert _denied(roles, "W9", {"tool_name": "Bash", "cwd": str(tmp_path),
                                 "tool_input": {"command": "rm -rf /tmp/whatever"}}) is False

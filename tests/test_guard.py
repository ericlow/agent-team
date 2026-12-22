"""team-guard hook tests — the QE black-box write-boundary (bash + jq, skipped if absent).

Drives bin/team-guard with crafted PreToolUse JSON, pointing the role-state dir at a
tmp path via AGENT_TEAM_ROLE_DIR. "deny" in stdout = the tool was blocked.

There is NO plan-gate (Eric, 2026-12-21): the QE explores the product freely with every
tool, writes its plan after, and that a plan exists is confirmed by the reviewer — not
blocked by this hook. The only hard rule here is that the QE writes under its qa/ dir only.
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
def test_qe_explores_freely_but_writes_only_under_qa(tmp_path):
    roles = tmp_path / "roles"
    roles.mkdir()
    (roles / "W1").write_text("qe")
    qa = tmp_path / "qa"
    (qa / "reports").mkdir(parents=True)
    bash = lambda c: {"tool_name": "Bash", "cwd": str(qa), "tool_input": {"command": c}}
    edit = lambda f: {"tool_name": "Edit", "cwd": str(qa), "tool_input": {"file_path": f}}
    D = lambda p: _denied(roles, "W1", p)

    # QE may run ANY command to explore the product — no plan-gate, with or without a plan
    assert D(bash("team-dev-qe --name x")) is False         # run the tool -> allowed
    assert D(bash("curl https://example.com/feed")) is False  # inspect a live feed -> allowed
    assert D(bash("psql -c 'select count(*) from articles'")) is False  # query the DB -> allowed
    assert D(bash("herdr agent prompt ag-dq-dev hi")) is False  # message teammate -> allowed

    # the ONE hard rule: writes land under the QE's qa/ dir only (black-box isolation)
    assert D(edit(str(qa / "SCENARIOS.md"))) is False        # write the plan under qa/ -> allowed
    assert D(edit(str(qa / "reports" / "r.md"))) is False     # subdir of qa/ -> allowed
    assert D(edit("/etc/passwd")) is True                    # edit source/outside -> blocked
    # the boundary canonicalizes, not a "/qa/" substring (QE blocker 2026-12-21)
    assert D(edit("/tmp/qa/evil")) is True                    # a different /qa/ dir -> blocked
    assert D(edit(str(qa / ".." / "bin" / "evil"))) is True   # qa/../ escape -> blocked


@pytest.mark.skipif(not HAVE, reason="needs bash + jq")
def test_unstamped_workspace_allows_everything(tmp_path):
    roles = tmp_path / "roles"
    roles.mkdir()
    # no role file for this workspace -> not a team agent -> allow (even a scary command)
    assert _denied(roles, "W9", {"tool_name": "Bash", "cwd": str(tmp_path),
                                 "tool_input": {"command": "rm -rf /tmp/whatever"}}) is False

"""The worker-startup state machine — the bug-prone core, isolated per the foil.

Everything here is a piece of *measured* behaviour, each tuned to a documented
failure mode:
- start_worker retries `herdr agent start` (a fresh worktree pane is sometimes
  not yet at its shell prompt → the first start fails instantly; ~6/10 first
  attempts in testing, 10/10 with retry).
- claude_trust pre-seeds ~/.claude.json so the "Bypass Permissions" warning is
  pre-empted (a filesystem/JSON write — a startup concern, not a git op).
- await_ready polls interactive_ready and, as a fallback, answers the bypass
  prompt if it is on screen, *before* any task is delivered.

Sleep is injectable so the control flow (retry N times; stop polling once ready)
is unit-testable without real time or a live herdr.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Callable

from . import herdr

_BYPASS_RE = re.compile(r"bypass permissions|yes, i accept", re.IGNORECASE)


def claude_trust(path: str) -> None:
    """Pre-accept Claude Code's workspace-trust dialog for `path` by seeding
    ~/.claude.json. Best-effort; never raises."""
    cfg = Path.home() / ".claude.json"
    if not cfg.exists():
        return
    try:
        data = json.loads(cfg.read_text() or "{}")
        data.setdefault("projects", {}).setdefault(path, {})["hasTrustDialogAccepted"] = True
        tmp = cfg.with_name(cfg.name + ".tmp")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, cfg)
    except Exception:
        pass


def start_worker(name: str, pane: str, model: str, *, role_file: str | None = None,
                 skip_permissions: bool = True, attempts: int = 3,
                 sleep: Callable[[float], None] = time.sleep) -> bool:
    """Start a Claude agent in a pane, retrying. Returns True once a start
    succeeds, False if every attempt fails."""
    for i in range(attempts):
        try:
            herdr.agent_start(name, pane, model, role_file=role_file,
                              skip_permissions=skip_permissions)
            return True
        except herdr.HerdrError:
            if i < attempts - 1:
                sleep(3)
    return False


def await_ready(name: str, grace_s: int = 120,
                sleep: Callable[[float], None] = time.sleep) -> bool:
    """Block until the agent is interactive_ready, answering the bypass-permissions
    prompt (press 2, Enter) if it appears. Returns False if never ready within
    grace_s seconds."""
    for _ in range(grace_s):
        a = herdr.agent_by_name(name)
        if a and a.get("interactive_ready"):
            return True
        screen = herdr.agent_read(name)
        if _BYPASS_RE.search(screen or ""):
            herdr.agent_send_keys(name, "2")
            herdr.agent_send_keys(name, "Enter")
        sleep(1)
    return False

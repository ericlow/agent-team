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
import shlex
import time
from pathlib import Path
from typing import Callable

from . import herdr

_BYPASS_RE = re.compile(r"bypass permissions|yes, i accept", re.IGNORECASE)


def cd_pane(pane: str, target: str, grace_s: int = 30,
            sleep: Callable[[float], None] = time.sleep) -> bool:
    """cd a pane's shell into `target` and confirm it landed, BEFORE starting an
    agent there. herdr roots a worktree pane at the worktree root, but the QE must
    run in its worktree's qa/ (so Claude auto-loads the qa/ CLAUDE.md role, not the
    repo's). Re-sends each tick so a not-yet-ready shell can't drop the cd. Returns
    False if it never confirms within grace_s."""
    want = str(Path(target).resolve())
    for _ in range(grace_s):
        p = herdr.pane_get(pane)
        cur = p.get("foreground_cwd") or p.get("cwd") or ""
        if cur and str(Path(cur).resolve()) == want:
            return True
        herdr.pane_run(pane, f"cd {shlex.quote(want)}")
        sleep(1)
    return False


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
                 settings_file: str | None = None, skip_permissions: bool = True,
                 attempts: int = 3, sleep: Callable[[float], None] = time.sleep) -> bool:
    """Start a Claude agent in a pane, retrying. Returns True once a start
    succeeds, False if every attempt fails. `settings_file` is passed through to
    install the team-guard hook (QE). The retry covers the measured "fresh worktree
    pane not yet at its shell prompt" flakiness (~6/10 first attempts)."""
    for i in range(attempts):
        try:
            herdr.agent_start(name, pane, model, role_file=role_file,
                              settings_file=settings_file, skip_permissions=skip_permissions)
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

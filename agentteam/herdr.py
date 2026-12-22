"""The single choke point for every herdr call.

The bug-class kill is not types — it's `shell=False` + captured output +
`json.loads`. With no shell pipe, the bash pipefail/SIGPIPE/`jq`-in-pipe class
that bit us repeatedly simply cannot occur. This module stays deliberately dumb:
run, check, parse, raise — plus thin wrappers for the handful of response shapes
we actually inspect. Keeping it dumb keeps the test fake faithful.
"""

from __future__ import annotations

import json
import re
import subprocess


class HerdrError(RuntimeError):
    def __init__(self, args: list[str], returncode: int, stderr: str):
        self.args_list = args
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(f"herdr {' '.join(args)} failed (exit {returncode}): {stderr.strip()}")


def run(*args: str, parse: bool = True, check: bool = True, timeout: float | None = None):
    """Run `herdr <args>`. Return parsed JSON (dict) or, with parse=False, raw
    stdout text. Raises HerdrError on a nonzero exit unless check=False."""
    proc = subprocess.run(["herdr", *args], capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise HerdrError(list(args), proc.returncode, proc.stderr)
    if not parse:
        return proc.stdout
    out = proc.stdout.strip()
    return json.loads(out) if out else {}


def server_running() -> bool:
    """True if the herdr server is up. Matches the status text directly — no pipe
    to `grep -q`, which is exactly the false-negative we hit in bash."""
    try:
        out = run("status", "server", parse=False, check=False)
    except Exception:
        return False
    return re.search(r"status:\s*running", out or "") is not None


def _result(payload: dict, key: str) -> list[dict]:
    return (payload.get("result") or {}).get(key, []) or []


def extract_pane(create_payload: dict) -> str:
    """Pull the pane id out of a workspace/worktree create response, tolerating
    the shape variants the bash `jq` fallback chain handled
    (.result.root_pane.pane_id // .result.root_pane // .result.pane.pane_id // .result.pane)."""
    r = create_payload.get("result") or {}
    for key in ("root_pane", "pane"):
        node = r.get(key)
        if isinstance(node, dict) and node.get("pane_id"):
            return node["pane_id"]
        if isinstance(node, str) and node:
            return node
    return ""


# --- read-only queries -------------------------------------------------------
def workspaces() -> list[dict]:
    return _result(run("workspace", "list"), "workspaces")


def agents() -> list[dict]:
    return _result(run("agent", "list"), "agents")


def agent_by_name(name: str) -> dict | None:
    for a in agents():
        if a.get("name") == name:
            return a
    return None


def worktrees(cwd: str) -> list[dict]:
    return _result(run("worktree", "list", "--cwd", cwd), "worktrees")


def panes(workspace: str) -> list[dict]:
    return _result(run("pane", "list", "--workspace", workspace), "panes")


def pane_get(pane: str) -> dict:
    return (run("pane", "get", pane, check=False).get("result") or {}).get("pane") or {}


# --- commands ----------------------------------------------------------------
def workspace_create(cwd: str, label: str) -> str:
    return extract_pane(run("workspace", "create", "--cwd", cwd, "--label", label, "--no-focus"))


def workspace_close(workspace_id: str) -> None:
    run("workspace", "close", workspace_id, check=False)  # positional arg


def worktree_create(cwd: str, base: str, branch: str, label: str,
                    path: str | None = None) -> str:
    """Create a herdr-managed git worktree. `path` (optional) places it where we
    say — we pass an in-tree path (<repo>/worktrees/<team>) so the files are
    IDE-inspectable instead of buried in ~/.herdr. herdr still nests it under the
    repo's source-checkout anchor node and can tear it down with worktree_remove."""
    args = ["worktree", "create", "--cwd", cwd, "--base", base, "--branch", branch,
            "--label", label, "--no-focus", "--trust-repository"]
    if path:
        args += ["--path", path]
    return extract_pane(run(*args))


def worktree_remove(workspace_id: str) -> None:
    """Remove a herdr-managed worktree: closes its workspace (and tabs) and deletes
    the worktree. Works because the worktree is herdr-managed (team teardown)."""
    run("worktree", "remove", "--workspace", workspace_id, "--force", check=False)


def pane_run(pane: str, command: str) -> None:
    """Send a command + Enter to a pane's shell. Used to cd the QE pane into qa/
    before its agent starts (a worktree pane is rooted at the worktree root)."""
    run("pane", "run", pane, command, check=False)


def tab_create(workspace: str, label: str | None = None, cwd: str | None = None) -> str:
    """Add a tab to `workspace` and return its root pane id. Used to seat extra
    team members (QE/Reviewer/PM) alongside the Dev in one team workspace."""
    args = ["tab", "create", "--workspace", workspace, "--no-focus"]
    if cwd:
        args += ["--cwd", cwd]
    if label:
        args += ["--label", label]
    return extract_pane(run(*args))


def agent_start(name: str, pane: str, model: str, *, role_file: str | None = None,
                settings_file: str | None = None, skip_permissions: bool = False,
                timeout_ms: int = 120000) -> None:
    """One start attempt. Raises HerdrError on failure — the retry lives in
    startup.py (the state machine), not here. `settings_file` registers a Claude
    settings file (used to install the team-guard PreToolUse hook for a QE)."""
    args = ["agent", "start", name, "--kind", "claude", "--pane", pane,
            "--timeout", str(timeout_ms), "--", "--model", model]
    if skip_permissions:
        args.append("--dangerously-skip-permissions")
    if role_file:
        args += ["--append-system-prompt-file", role_file]
    if settings_file:
        args += ["--settings", settings_file]
    run(*args)


def agent_prompt(name: str, text: str) -> None:
    run("agent", "prompt", name, text, check=False)


def agent_send_keys(name: str, *keys: str) -> None:
    run("agent", "send-keys", name, *keys, check=False)


def agent_read(name: str) -> str:
    return run("agent", "read", name, parse=False, check=False) or ""


def agent_wait(name: str, until: list[str], timeout_ms: int) -> dict:
    args = ["agent", "wait", name]
    for u in until:
        args += ["--until", u]
    args += ["--timeout", str(timeout_ms)]
    return run(*args, check=False)

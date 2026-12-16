"""Git operations — repo discovery, base-branch detection, worktree reset.

Ports hh_repo, hh_base_branch, and hh_clean_worktree. (Worktree *creation* goes
through herdr, not here; and the ~/.claude.json trust-seed lives in startup.py,
since it's a worker-startup concern, not a git op.)
"""

from __future__ import annotations

import os
import subprocess


def _git(cwd: str, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True,
                          check=check)


def repo_root(cwd: str | None = None) -> str:
    """git root of cwd, or cwd itself when not in a repo. Mirrors hh_repo."""
    cwd = cwd or os.getcwd()
    p = _git(cwd, "rev-parse", "--show-toplevel")
    return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else cwd


def base_branch(repo: str) -> str:
    """Default branch: origin/HEAD if known, else main/master if present, else
    the current branch. Mirrors hh_base_branch."""
    p = _git(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if p.returncode == 0 and p.stdout.strip():
        return p.stdout.strip().removeprefix("origin/")
    for candidate in ("main", "master"):
        if _git(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{candidate}").returncode == 0:
            return candidate
    p = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    return p.stdout.strip() or "main"


def clean_worktree(path: str, base: str, branch: str) -> None:
    """Bring a reused worktree to a clean slate: fetch, hard-reset to the base
    (prefer origin/<base>), drop stray files, start a fresh branch. Mirrors
    hh_clean_worktree. Best-effort — each step tolerates failure."""
    _git(path, "fetch", "--quiet", "--all")
    baseref = base
    if _git(path, "rev-parse", "--verify", "--quiet", f"origin/{base}").returncode == 0:
        baseref = f"origin/{base}"
    _git(path, "reset", "--hard", baseref, "--quiet")
    _git(path, "clean", "-fdq")
    _git(path, "checkout", "-B", branch, baseref, "--quiet")

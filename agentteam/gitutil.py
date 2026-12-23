"""Git operations — repo discovery, base-branch detection, worktree reset, local
ignore. Ports hh_repo, hh_base_branch, hh_clean_worktree. Worktree *creation* goes
through herdr (`herdr worktree create --path`), not here — herdr nests it under the
repo anchor and owns teardown. The ~/.claude.json trust-seed lives in startup.py.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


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


def git_exclude(repo: str, pattern: str) -> None:
    """Add `pattern` to .git/info/exclude — git's LOCAL, uncommitted ignore. Used
    for the in-tree `worktrees/` dir: a worktree nested inside the project shows as
    untracked, and this hides it without touching the repo's committed .gitignore.
    Idempotent; best-effort."""
    try:
        p = _git(repo, "rev-parse", "--git-common-dir")
        gitdir = p.stdout.strip() or ".git"
        if not os.path.isabs(gitdir):
            gitdir = os.path.join(repo, gitdir)
        excl = Path(gitdir) / "info" / "exclude"
        excl.parent.mkdir(parents=True, exist_ok=True)
        lines = excl.read_text().splitlines() if excl.exists() else []
        if pattern in lines:
            return
        sep = "" if (not lines or lines[-1] == "") else "\n"
        with excl.open("a") as f:
            f.write(f"{sep}{pattern}\n")
    except Exception:
        pass


def clear_stale_worktree(repo: str, path: str, branch: str | None = None) -> bool:
    """Remove a leftover git worktree at `path` (and delete `branch`) so a fresh one
    can be created there. Best-effort; returns True if it cleared anything.

    For the not-idempotent-against-orphans bug (AGE-203): a team-create run that died
    after `git worktree add` but before herdr registered the workspace leaves the
    worktree dir + branch behind. The next run's `herdr worktree create` then hits
    `fatal: '<path>' already exists` and the whole command aborts. Callers must first
    confirm no LIVE herdr member is bound to the path — this only clears orphans."""
    cleared = False
    target = Path(path).resolve()
    listing = _git(repo, "worktree", "list", "--porcelain").stdout
    registered = any(
        line.startswith("worktree ") and Path(line[len("worktree "):]).resolve() == target
        for line in listing.splitlines())
    if registered:
        _git(repo, "worktree", "remove", "--force", path)
        cleared = True
    if target.exists():                       # unregistered leftover dir, or a failed remove
        shutil.rmtree(target, ignore_errors=True)
        cleared = True
    if cleared:
        _git(repo, "worktree", "prune")       # drop the registry entry so the branch frees up
    if branch and _git(repo, "show-ref", "--verify", "--quiet",
                       f"refs/heads/{branch}").returncode == 0:
        _git(repo, "branch", "-D", branch)
        cleared = True
    return cleared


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

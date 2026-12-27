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


def is_git_repo(cwd: str | None = None) -> bool:
    """True if `cwd` is inside a git work tree. `repo_root` returns cwd unchanged for a
    non-git dir, so callers that then reach herdr/git must check this and fail cleanly."""
    cwd = cwd or os.getcwd()
    return _git(cwd, "rev-parse", "--is-inside-work-tree").returncode == 0


def main_repo_root(cwd: str | None = None) -> str:
    """The MAIN working tree of the repo, even when `cwd` is inside a linked worktree
    (a team member runs team-add from worktrees/<tk>-qe/qa). `git worktree list` lists
    the main worktree first. Falls back to repo_root for a plain (non-worktree) repo."""
    cwd = cwd or os.getcwd()
    p = _git(cwd, "worktree", "list", "--porcelain")
    if p.returncode == 0:
        for line in p.stdout.splitlines():
            if line.startswith("worktree "):
                return line[len("worktree "):].strip()
    return repo_root(cwd)


def is_detached_head(repo: str) -> bool:
    """True if HEAD is detached (not on a branch). A team can still be built off the
    current commit, but the user isn't on a branch — worth a heads-up."""
    return _git(repo, "symbolic-ref", "--quiet", "HEAD").returncode != 0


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


def has_commits(repo: str) -> bool:
    """True if the repo has at least one commit (a resolvable HEAD). A freshly
    `git init`'d repo has an unborn branch and no HEAD, so there is no base ref to
    branch a worktree from — `git worktree add` fails with 'invalid reference: HEAD'."""
    return _git(repo, "rev-parse", "--verify", "--quiet", "HEAD").returncode == 0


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


class WorktreeHasWork(Exception):
    """A worktree's branch carries commits beyond base — it is the member's committed
    work surviving (e.g. a herdr restart), NOT an orphan. Clearing it would silently
    destroy that work, so clear_stale_worktree refuses and raises this instead."""


def _branch_has_work(repo: str, base: str, branch: str) -> bool:
    """True if `branch` has commits beyond `base` (real work, not an empty orphan at
    base). Conservative: if the comparison can't be made, assume work is present so we
    never delete a branch we failed to prove empty."""
    if _git(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}").returncode != 0:
        return False                          # no such branch — nothing to lose
    p = _git(repo, "rev-list", "--count", f"{base}..{branch}")
    if p.returncode != 0:
        return True                           # couldn't compare → treat as precious
    return p.stdout.strip() not in ("", "0")


def branch_exists(repo: str, branch: str) -> bool:
    """True if a local branch `branch` exists."""
    return _git(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0


def branch_has_work(repo: str, base: str, branch: str) -> bool:
    """Public: does `branch` carry commits beyond `base`? Used by callers pruning
    dangling team branches so they never delete committed work (data-loss guard)."""
    return _branch_has_work(repo, base, branch)


def clear_stale_worktree(repo: str, path: str, branch: str | None = None,
                         base: str | None = None) -> bool:
    """Remove a leftover git worktree at `path` (and delete `branch`) so a fresh one
    can be created there. Best-effort; returns True if it cleared anything.

    For the not-idempotent-against-orphans bug (AGE-203): a team-create run that died
    after `git worktree add` but before herdr registered the workspace leaves the
    worktree dir + branch behind. The next run's `herdr worktree create` then hits
    `fatal: '<path>' already exists` and the whole command aborts. Callers must first
    confirm no LIVE herdr member is bound to the path — this only clears orphans.

    Two safety rails, since this destroys state:
    - `path` must be under `<repo>/worktrees/` — never the main checkout (ValueError).
    - If `base` is given and `branch` has commits beyond it, the branch holds the
      member's committed work (e.g. the Dev's `<pfx>/<tk>` surviving a herdr restart,
      where the worktree has no live workspace but the commits are real). Deleting it
      would lose that work silently, so refuse and raise WorktreeHasWork — nothing is
      touched. The genuine AGE-203 orphan is an empty branch at base and still clears."""
    wroot = Path(repo).resolve() / "worktrees"
    target = Path(path).resolve()
    if target != wroot and wroot not in target.parents:
        raise ValueError(f"clear_stale_worktree refuses a path outside {wroot}: {target}")
    if branch and base and _branch_has_work(repo, base, branch):
        raise WorktreeHasWork(
            f"branch '{branch}' has commits beyond '{base}' — not an orphan, preserving it")

    cleared = False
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
        _git(repo, "branch", "-D", branch)    # safe: proven empty (or no base) above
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

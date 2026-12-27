"""Command entry points — thin wrappers over roster/pool. One per console script.

Parsing mirrors the bash semantics: an optional leading tier (opus/sonnet/haiku)
that defaults when the first arg isn't a tier. Errors are exceptions caught here
and turned into a clean message + exit code.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import gitutil, herdr, naming, pool, roster


def _die(msg: str, code: int = 1):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


# Known herdr error codes → a human line, so a failure never leaks the raw command+JSON.
_HERDR_FRIENDLY = {
    "worktree_operation_in_progress":
        "another team operation is already in progress for this repo — wait a moment and re-run.",
}


def _friendly_herdr(e: "herdr.HerdrError") -> str:
    """Turn a herdr failure into a human line: map known codes, else show just herdr's
    message (dropping the raw command + JSON envelope)."""
    try:
        err = (json.loads(e.stderr or "") or {}).get("error", {})
        code, msg = err.get("code", ""), err.get("message", "")
    except Exception:
        code, msg = "", ""
    if code in _HERDR_FRIENDLY:
        return _HERDR_FRIENDLY[code]
    return f"team operation failed: {msg}" if msg else str(e)


def _require_server():
    if not herdr.server_running():
        _die("herdr server is not running — start herdr first.")


def _ctx():
    if not gitutil.is_git_repo():
        _die("not a git repo — cd into a git repo first (or run `git init` and make a "
             "commit). Team commands operate on the current directory's repo.")
    repo = gitutil.repo_root()
    return repo, roster.resolve_prefix(repo)   # bumps on cross-repo prefix collision


def _split_tier(args: list[str], default: str):
    """(tier, rest) — consume a leading tier if present, else default."""
    if args and naming.is_tier(args[0]):
        return args[0], args[1:]
    return default, args


def _opus_note(tier: str):
    if tier == "opus":
        print("⚠ Opus (~2-3x Sonnet working-tokens, often less output) — reserve for "
              "hard/architectural/risky work.", file=sys.stderr)


# --- team-up -----------------------------------------------------------------
def team_up(argv=None):
    _require_server()
    repo, pfx = _ctx()
    print(f"Booting the {pfx} team in {repo}")
    fails = 0
    roster_def = [("PM", "claude-opus-4-8", "pm"),
                  ("TL", "claude-opus-4-8", "tl"),
                  ("REVIEW", "claude-opus-4-8", "reviewer")]
    for suffix, model, role in roster_def:
        if not roster.ensure_standing(f"{pfx}_{suffix}", model, role, repo, pfx):
            fails += 1
            print(f"  (continuing past {suffix})", file=sys.stderr)
    if not roster.ensure_qe(repo, pfx):
        fails += 1
        print("  (continuing past QE)", file=sys.stderr)
    if fails:
        print(f"⚠ {fails} agent(s) did not start — re-run team-up to retry.", file=sys.stderr)
    print(f"{pfx}_TL can now delegate:  team-task [opus|sonnet|haiku] \"<task>\" [TICKET-NNN]")


# --- team-worker (explicit always-new) ---------------------------------------
def team_worker(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    tier, rest = _split_tier(args, "sonnet")
    task = rest[0] if len(rest) > 0 else None
    ticket = rest[1] if len(rest) > 1 else None
    _opus_note(tier)
    _require_server()
    repo, pfx = _ctx()
    print(f"Spawning a {tier} worker in {repo} ...", file=sys.stderr)
    res = roster.spawn_worker(repo, pfx, tier, task, ticket)
    if not res["ready"]:
        print(f"  ! {res['name']} did not reach interactive readiness.", file=sys.stderr)
    if task:
        print(f"Tasked {res['name']}.", file=sys.stderr)
    print(res["name"])
    print(f"  label={res['label']}  branch={res['branch']}  model={res['model']}", file=sys.stderr)


# --- team-task (reuse-first) --------------------------------------------------
def team_task(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    force_new = "--new" in args
    args = [a for a in args if a != "--new"]
    tier, rest = _split_tier(args, "sonnet")
    task = rest[0] if len(rest) > 0 else None
    ticket = rest[1] if len(rest) > 1 else None
    if not task:
        _die('usage: team-task [opus|sonnet|haiku] "<task>" [TICKET-NNN] [--new]  (tier defaults to sonnet)')
    _opus_note(tier)
    _require_server()
    repo, pfx = _ctx()
    print(f"Worker pool for {pfx}:", file=sys.stderr)
    _print_summary(repo, pfx)
    res = roster.reuse_or_spawn(repo, pfx, tier, task, ticket, force_new)
    if res.get("reused"):
        print(f"Reused idle worker {res['name']} (branch {res['branch']}).", file=sys.stderr)
    print(res["name"])


# --- team-pool ---------------------------------------------------------------
def _print_summary(repo, pfx):
    for word, free, busy in pool.summary(repo, pfx):
        print(f"  {word:<6} {free} free, {busy} busy", file=sys.stderr)


def team_pool(argv=None):
    _require_server()
    repo, pfx = _ctx()
    print(f"Worker pool for {pfx} ({repo}):")
    for word, free, busy in pool.summary(repo, pfx):
        print(f"  {word:<6} {free} free, {busy} busy")
    lines = pool.pool_lines(repo, pfx)
    if lines:
        print(f"\n  {'TIER':<8} {'STATUS':<9} {'READY':<7} NAME")
        for word, status, ready, name in lines:
            print(f"  {word:<8} {str(status):<9} {str(ready):<7} {name}")


# --- teams (mode = role composition; one in-tree worktree PER MEMBER, each its
#     own line under the repo anchor) --
def _split_name(args: list[str]) -> tuple[str | None, list[str]]:
    """Consume `--name <id>` if present → (name, rest)."""
    if "--name" in args:
        i = args.index("--name")
        name = args[i + 1] if i + 1 < len(args) else None
        return name, args[:i] + args[i + 2:]
    return None, args


def _split_flag(args: list[str], flag: str):
    """(present, rest) — consume a boolean flag like --sre if present."""
    if flag in args:
        return True, [a for a in args if a != flag]
    return False, args


def _team(mode: str, default_tier: str, usage: str, argv):
    raw = list(sys.argv[1:] if argv is None else argv)
    sre, raw = _split_flag(raw, "--sre")          # opt-in production-monitor member
    name, args = _split_name(raw)
    tier = args[0] if args and naming.is_tier(args[0]) else default_tier
    if args and not naming.is_tier(args[0]):
        _die(usage)
    if sre:
        mode = mode + "+sre"                      # -> dev+qe+sre / dev+qe+pm+sre
    _opus_note(tier)
    _require_server()
    repo, pfx = _ctx()
    try:
        res = roster.ensure_team(repo, pfx, mode, tier, name)
    except herdr.HerdrError as e:  # subclass of RuntimeError — catch it FIRST
        _die(_friendly_herdr(e))
    except RuntimeError as e:      # our own guards (no commits / file at path / ...)
        _die(str(e))
    print(res["teamkey"])


def team_dev_qe(argv=None):           # dev is the lead here → Opus default
    _team("dev+qe", "opus",
          'usage: team-dev-qe [opus|sonnet|haiku] [--sre] [--name <id>]', argv)


def team_pm_dev_qe(argv=None):
    _team("dev+qe+pm", "sonnet",
          'usage: team-pm-dev-qe [opus|sonnet|haiku] [--sre] [--name <id>]', argv)


def team_add(argv=None):
    """Add a fresh (clean-context) member of an existing role to a running team.
    Infers the team from the caller's worktree (a member running it adds to its own
    team), or falls back to the repo's sole team, or an explicit --team <teamkey>."""
    usage = "usage: team-add <dev|qe|review|pm|sre> [opus|sonnet|haiku] [--team <teamkey>]"
    args = list(sys.argv[1:] if argv is None else argv)
    team = None
    if "--team" in args:
        i = args.index("--team")
        team = args[i + 1] if i + 1 < len(args) else None
        args = args[:i] + args[i + 2:]
    if not args or not naming.is_base_role(args[0]):
        _die(usage)
    base = args[0]
    tier = args[1] if len(args) > 1 and naming.is_tier(args[1]) else "sonnet"
    _opus_note(tier)
    _require_server()
    if not gitutil.is_git_repo():
        _die("not a git repo — run team-add from inside a repo that already has a team.")
    repo = gitutil.main_repo_root()            # resolve the main checkout from a member's worktree
    pfx = roster.resolve_prefix(repo)
    if team is None:
        team = roster.team_of_path(repo, pfx, str(Path.cwd()))   # infer from the caller's worktree
    if team is None:
        ts = roster.teams(repo, pfx)
        if len(ts) == 1:
            team = ts[0]["teamkey"]
        else:
            names = ", ".join(t["teamkey"] for t in ts) or "none"
            _die("could not tell which team — run from inside a team member's worktree, or pass "
                 f"--team <teamkey>. teams on this repo: {names}.")
    try:
        m = roster.add_member(repo, pfx, team, base, tier)
    except herdr.HerdrError as e:
        _die(_friendly_herdr(e))
    except RuntimeError as e:
        _die(str(e))
    print(f"added {m['name']} (role {m['role']}) to team {team}")


def team_ls(argv=None):
    _require_server()
    repo, pfx = _ctx()
    ts = roster.teams(repo, pfx)
    if not ts:
        print(f"No teams for {pfx} in {repo}.")
        return
    print(f"Teams for {pfx} ({repo}):")
    for t in ts:
        branch = t.get("branch") or "?"
        print(f"  {t['teamkey']:<10} branch={branch:<16} {', '.join(t['members']) or '(no members)'}")


def team_rm(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        _die("usage: team-rm <teamkey>   (see team-ls)")
    tk = args[0]
    _require_server()
    repo, pfx = _ctx()
    removed = roster.remove_team(repo, pfx, tk)
    if not removed:
        _die(f"no team '{tk}' for {pfx} in {repo} (see team-ls)")
    print(f"removed team {tk} ({', '.join(removed)})")


# --- team-watch --------------------------------------------------------------
def team_watch(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        _die("usage: team-watch <agent-name> [timeout-ms] [--notify <tl>]")
    name = args[0]
    notify = None
    timeout = 1800000
    i = 1
    while i < len(args):
        if args[i] == "--notify" and i + 1 < len(args):
            notify = args[i + 1]
            i += 2
        elif args[i].isdigit():
            timeout = int(args[i])
            i += 1
        else:
            i += 1
    # Phase 1: let a just-delivered task spin up. Phase 2: block until it settles.
    herdr.agent_wait(name, ["working"], 20000)
    res = herdr.agent_wait(name, ["done", "blocked", "idle"], timeout)
    status = (res.get("result", {}).get("agent", {}) or {}).get("agent_status", "unknown")
    msg = f"WORKER {name} reached: {status} — review it: herdr agent read {name}"
    print(msg)
    if notify:
        herdr.agent_prompt(notify, msg)

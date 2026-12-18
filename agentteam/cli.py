"""Command entry points — thin wrappers over roster/pool. One per console script.

Parsing mirrors the bash semantics: an optional leading tier (opus/sonnet/haiku)
that defaults when the first arg isn't a tier. Errors are exceptions caught here
and turned into a clean message + exit code.
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import gitutil, herdr, naming, pool, roster


def _die(msg: str, code: int = 1):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def _require_server():
    if not herdr.server_running():
        _die("herdr server is not running — start herdr first.")


def _ctx():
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


# --- team-dev-qe / team-pm-dev-qe (task-less roster boots) -------------------
def team_dev_qe(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    tier = args[0] if args else "opus"            # dev is the lead here → Opus default
    if not naming.is_tier(tier):
        _die("usage: team-dev-qe [opus|sonnet|haiku]   (tier picks the dev's model; defaults to opus)")
    _opus_note(tier)
    _require_server()
    repo, pfx = _ctx()
    print(f"Booting a {tier} dev worker (idle) ...", file=sys.stderr)
    res = roster.spawn_worker(repo, pfx, tier)
    # QE shares the dev's worktree: root it in that worktree's qa/ so the
    # handoff tool + deployed system are co-located, no cross-checkout path.
    qa_dir = str(Path(res["path"]) / "qa") if res.get("path") else None
    roster.ensure_qe(repo, pfx, qa_dir)
    print(res["name"])


def team_pm_dev_qe(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    tier = args[0] if args else "sonnet"
    if not naming.is_tier(tier):
        _die("usage: team-pm-dev-qe [opus|sonnet|haiku]   (tier picks the dev's model; defaults to sonnet)")
    _opus_note(tier)
    _require_server()
    repo, pfx = _ctx()
    roster.ensure_standing(f"{pfx}_PM", "claude-opus-4-8", "pm", repo, pfx)
    print(f"Booting a {tier} dev worker (idle) ...", file=sys.stderr)
    res = roster.spawn_worker(repo, pfx, tier)
    # QE shares the dev's worktree (see team_dev_qe); PM stays in the checkout.
    qa_dir = str(Path(res["path"]) / "qa") if res.get("path") else None
    roster.ensure_qe(repo, pfx, qa_dir)
    print(res["name"])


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

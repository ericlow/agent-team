"""Pure naming/derivation logic — no side effects, fully unit-testable.

This is the crown jewel for tests: every function here is a pure mapping from
inputs to a string/number, ported 1:1 from the bash helpers in lib/common.sh
(hh_prefix, hh_tier, hh_worker_label*, hh_next_worker_id, hh_tl_name, branch
naming, standing-agent names). Keep it dependency-free and side-effect-free.
"""

from __future__ import annotations

import hashlib
import os
import re

# Max sanitized-name length. A herdr agent name is `<pfx>-<teamkey>-<role>` and must be
# <= 32 chars ([a-z][a-z0-9_-]{0,31}). Worst case: pfx(2)+"-"+abbr(3,"dqp")+"-"+slug+
# "-"+role(6,"review") = 14 + slug, so slug <= 18; 16 leaves margin.
_MAX_SLUG = 16

# Model tiers → (model id, ModelWord). The ModelWord is the capitalised token
# used in worker labels (HE_dev-Sonnet-2). Mirrors hh_tier.
_TIERS: dict[str, tuple[str, str]] = {
    "opus": ("claude-opus-4-8", "Opus"),
    "sonnet": ("claude-sonnet-4-6", "Sonnet"),
    "haiku": ("claude-haiku-4-5-20251001", "Haiku"),
}

# A ticket id like HYP-204 / ENG-12 — reused verbatim as a branch name.
_TICKET_RE = re.compile(r"^[A-Za-z]+-[0-9]+")


def is_tier(tier: str) -> bool:
    """True if `tier` is a known model tier (opus/sonnet/haiku)."""
    return tier in _TIERS


def tier_model(tier: str) -> str:
    """Model id for a tier, e.g. 'opus' -> 'claude-opus-4-8'. Raises on unknown."""
    return _TIERS[tier][0]


def tier_word(tier: str) -> str:
    """Capitalised model word for a tier, e.g. 'opus' -> 'Opus'. Raises on unknown."""
    return _TIERS[tier][1]


def prefix(repo: str) -> str:
    """Two-letter uppercase label prefix from the repo folder name.

    'hyperhat' -> 'HY', 'cos-orchestrator' -> 'CO'. Mirrors hh_prefix.
    """
    base = os.path.basename(repo.rstrip("/"))
    return base[:2].upper()


def prefix_lc(repo_or_prefix: str) -> str:
    """Lowercase 2-letter prefix. Accepts a repo path or an already-derived prefix."""
    p = repo_or_prefix if len(repo_or_prefix) == 2 and repo_or_prefix.isalpha() else prefix(repo_or_prefix)
    return p.lower()


def standing_label(pfx: str, role_suffix: str) -> str:
    """Standing-agent workspace label, e.g. ('HE','PM') -> 'HE_PM'."""
    return f"{pfx}_{role_suffix}"


def standing_name(label: str) -> str:
    """herdr agent name for a standing label: 'HE_PM' -> 'he-pm'. Mirrors the
    lowercase-and-hyphenate step in hh_ensure_standing / team-up."""
    return label.lower().replace("_", "-")


def tl_name(pfx: str) -> str:
    """The TL's herdr agent name, e.g. 'HE' -> 'he-tl'. Mirrors hh_tl_name."""
    return f"{pfx.lower()}-tl"


def qe_name(pfx: str) -> str:
    """The QE's herdr agent name, e.g. 'HE' -> 'he-qe'."""
    return f"{pfx.lower()}-qe"


def worker_label_prefix(pfx: str, word: str) -> str:
    """Label prefix shared by a tier's workers: ('HE','Sonnet') -> 'HE_dev-Sonnet-'.

    The lowercase '_dev-' segment sorts workers after the uppercase standing
    roster in the herdr sidebar. Mirrors hh_worker_label_prefix.
    """
    return f"{pfx}_dev-{word}-"


def worker_label(pfx: str, word: str, worker_id: int) -> str:
    """Full worker label: ('HE','Sonnet',2) -> 'HE_dev-Sonnet-2'. Mirrors hh_worker_label."""
    return f"{pfx}_dev-{word}-{worker_id}"


def worker_name(pfx: str, tier: str, worker_id: int) -> str:
    """Worker herdr agent name: ('HE','sonnet',2) -> 'he-sonnet-2'."""
    return f"{pfx.lower()}-{tier}-{worker_id}"


def next_worker_id(labels: list[str], pfx: str, word: str,
                   branches: list[str] | None = None) -> int:
    """Next per-tier worker id: highest existing numeric suffix + 1.

    Pure: the caller queries herdr. Counts two id sources so an id is never
    reused: live workspace `labels` (AG_dev-Opus-1) AND on-disk worktree
    `branches` (ag/opus-1). A worktree left behind after its workspace closed is
    invisible in `labels`, so ignoring it would reissue the same id and collide
    on `worktree create` (the directory already exists). Mirrors hh_next_worker_id
    for the label side; the branch side is the orphan-worktree fix. Empty -> 1.
    """
    lp = worker_label_prefix(pfx, word)            # AG_dev-Opus-
    bp = f"{pfx.lower()}/{word.lower()}-"          # ag/opus-  (matches branch_name)
    highest = 0
    for label in labels:
        if label.startswith(lp):
            suffix = label[len(lp):]
            if suffix.isdigit():
                highest = max(highest, int(suffix))
    for branch in branches or ():
        if branch.startswith(bp):
            suffix = branch[len(bp):]
            if suffix.isdigit():
                highest = max(highest, int(suffix))
    return highest + 1


def branch_name(pfx_lc: str, tier: str, worker_id: int, ticket: str | None = None) -> str:
    """Branch for a worker: a ticket id verbatim if given (HYP-204), else a
    per-worker work branch like 'he/sonnet-2'. Mirrors the branch logic in
    team-worker/team-task.
    """
    if ticket and _TICKET_RE.match(ticket):
        return ticket
    return f"{pfx_lc}/{tier}-{worker_id}"


# --- teams -------------------------------------------------------------------
# A team mode -> (teamkey abbreviation, ordered member roles). The Reviewer is in
# every team; the Dev is always first (it owns the worktree's root pane). The SRE is
# OPT-IN via the +sre modes (it is a standing Opus agent that watches production after
# the Dev hands a feature off) — a team only spins one up when it asks for it (--sre).
_MODES: dict[str, tuple[str, list[str]]] = {
    "dev+qe":        ("dq",   ["dev", "qe", "review"]),
    "dev+qe+pm":     ("dqp",  ["dev", "qe", "review", "pm"]),
    "dev+qe+sre":    ("dqs",  ["dev", "qe", "review", "sre"]),
    "dev+qe+pm+sre": ("dqps", ["dev", "qe", "review", "pm", "sre"]),
}

# Non-dev roles run on Opus (QE upgraded 2026-12-17; Reviewer/PM match the old
# standing roster; SRE reasons over prod signals). The Dev's model is the chosen tier.
_ROLE_OPUS = {"qe", "review", "pm", "sre"}


def is_mode(mode: str) -> bool:
    return mode in _MODES


def mode_roles(mode: str) -> list[str]:
    """Ordered member roles for a mode, e.g. 'dev+qe' -> ['dev','qe','review']."""
    return list(_MODES[mode][1])


_BASE_ROLES = ("dev", "qe", "review", "pm", "sre")


def is_base_role(role: str) -> bool:
    """True if `role` is a base team role that team-add can add (dev/qe/review/pm/sre)."""
    return role in _BASE_ROLES


def base_role(role: str) -> str:
    """A role without its duplicate-suffix number: 'dev2' -> 'dev', 'qe' -> 'qe'. The base
    drives model tier, role template and QE/SRE special-casing; the full role (with the
    number) drives the member's unique label / branch / worktree / agent name."""
    return re.sub(r"\d+$", "", role)


def role_model(role: str, dev_tier: str) -> str:
    """Model id for a team member: the chosen tier for the Dev, Opus for the rest. Keys
    off the BASE role, so a duplicate 'qe2' is still Opus and 'dev2' still takes the tier."""
    return tier_model("opus") if base_role(role) in _ROLE_OPUS else tier_model(dev_tier)


def next_member_role(existing_roles, base: str) -> str:
    """Role string for a NEW member of `base`, given the team's current roles: the first
    of a base is bare ('dev'), the next are numbered ('dev2', 'dev3', ...). Also returns
    the bare base when adding a role the team doesn't have yet."""
    existing = set(existing_roles)
    if base not in existing:
        return base
    i = 2
    while f"{base}{i}" in existing:
        i += 1
    return f"{base}{i}"


def teamkey(mode: str, name: str | None = None) -> str:
    """Stable per-team key: the mode abbreviation for a default team, '<abbr>-<name>'
    for a named one. ('dev+qe', None) -> 'dq'; ('dev+qe', 'foo') -> 'dq-foo'.

    The name is lowercased and sanitized to [a-z0-9-] because the herdr agent name
    is derived from the teamkey (member_name), and herdr requires agent names to be
    lowercase ([a-z][a-z0-9_-]). So ('dev+qe', 'MAIN') -> 'dq-main', not 'dq-MAIN'
    (which produced the invalid agent name 'he-dq-MAIN-dev' and failed every start)."""
    abbr = _MODES[mode][0]
    if not name or name == "default":
        return abbr
    slug = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")
    if len(slug) > _MAX_SLUG:
        # Cap length (the derived agent name must fit 32 chars) and append a short
        # hash of the original name so two distinct long names don't collide.
        h = hashlib.sha1(name.encode()).hexdigest()[:3]
        slug = slug[: _MAX_SLUG - 4].rstrip("-") + "-" + h
    return f"{abbr}-{slug}" if slug else abbr


def team_label(pfx: str, tk: str) -> str:
    """herdr workspace label for a team node: ('AG','dq') -> 'AG_dq'."""
    return f"{pfx}_{tk}"


def team_branch(pfx_lc: str, tk: str) -> str:
    """The team's single branch: ('ag','dq') -> 'ag/dq'."""
    return f"{pfx_lc}/{tk}"


def member_name(pfx_lc: str, tk: str, role: str) -> str:
    """herdr agent name for a team member: ('ag','dq','dev') -> 'ag-dq-dev'."""
    return f"{pfx_lc}-{tk}-{role}"


# Members each get their OWN git worktree (so herdr nests each as its own line
# under the repo anchor). The Dev owns the team branch/worktree; the others get a
# sibling worktree on a throwaway branch and read the Dev's COMMITTED work via the
# shared object store. Role suffix uses '_' while teamkey names use '-', so a label
# parses back unambiguously (AG_dq-foo_qe -> team 'dq-foo', role 'qe').
_MEMBER_ROLE_SUFFIXES = ("qe", "review", "pm", "sre")
# A member label ends with `_<baserole><optional digits>` (e.g. _qe, _qe2, _dev2). The
# bare Dev (AG_dq) has no such suffix. tk uses '-', the role separator '_', so this never
# bites into a teamkey. Used by parse_member_label to round-trip duplicate-role members.
_ROLE_SUFFIX_RE = re.compile(r"_(?:dev|" + "|".join(_MEMBER_ROLE_SUFFIXES) + r")\d*$")


def member_label(pfx: str, tk: str, role: str) -> str:
    """Workspace label for a member line: Dev keeps the plain team label
    ('AG','dq','dev') -> 'AG_dq'; others are role-suffixed -> 'AG_dq_qe'."""
    return team_label(pfx, tk) if role == "dev" else f"{pfx}_{tk}_{role}"


def member_branch(pfx_lc: str, tk: str, role: str) -> str:
    """Branch for a member's worktree: Dev on the team branch ('ag','dq','dev')
    -> 'ag/dq'; others on a throwaway sibling -> 'ag/dq-qe' (git needs a distinct
    branch per worktree; they never commit — they read the Dev's branch)."""
    return team_branch(pfx_lc, tk) if role == "dev" else f"{pfx_lc}/{tk}-{role}"


def member_subdir(tk: str, role: str) -> str:
    """In-tree worktree subdir under worktrees/: Dev -> 'dq', others -> 'dq-qe'."""
    return tk if role == "dev" else f"{tk}-{role}"


def parse_member_label(pfx: str, label: str) -> tuple[str, str] | None:
    """Inverse of member_label: a workspace label -> (teamkey, role), or None if it
    is not a team-member label. 'AG_dq' -> ('dq','dev'); 'AG_dq_qe' -> ('dq','qe');
    'AG_dq-foo_review' -> ('dq-foo','review'). Rejects the pool worker label
    ('AG_dev-Opus-2') so team listing never mistakes a loose worker for a team."""
    head = f"{pfx}_"
    if not label.startswith(head):
        return None
    rest = label[len(head):]
    if not rest or rest.startswith("dev-"):      # pool worker label (AG_dev-Opus-2)
        return None
    m = _ROLE_SUFFIX_RE.search(rest)             # _<baserole><digits?> at the end
    if m:
        tk = rest[: m.start()]
        return (tk, rest[m.start() + 1:]) if tk else None
    return (rest, "dev")                          # bare Dev (AG_dq)

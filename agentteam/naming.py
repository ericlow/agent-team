"""Pure naming/derivation logic — no side effects, fully unit-testable.

This is the crown jewel for tests: every function here is a pure mapping from
inputs to a string/number, ported 1:1 from the bash helpers in lib/common.sh
(hh_prefix, hh_tier, hh_worker_label*, hh_next_worker_id, hh_tl_name, branch
naming, standing-agent names). Keep it dependency-free and side-effect-free.
"""

from __future__ import annotations

import os
import re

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

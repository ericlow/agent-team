"""Unit tests for the pure naming logic — the regression coverage bash lacked.

These pin the exact string conventions the bash version produced, so the port
can't silently drift the labels/branches herdr and the role prompts depend on.
"""

import pytest

from agentteam import naming


def test_prefix_from_folder():
    assert naming.prefix("/Users/eric/projects/hyperhat") == "HY"
    assert naming.prefix("/x/cos-orchestrator") == "CO"
    assert naming.prefix("/x/Health-Insurance-News-Agent") == "HE"
    assert naming.prefix("/x/agent-team/") == "AG"  # trailing slash tolerated


def test_tier_mapping():
    assert naming.tier_model("opus") == "claude-opus-4-8"
    assert naming.tier_model("sonnet") == "claude-sonnet-4-6"
    assert naming.tier_model("haiku") == "claude-haiku-4-5-20251001"
    assert naming.tier_word("opus") == "Opus"
    assert naming.is_tier("sonnet") and not naming.is_tier("turbo")


def test_tier_unknown_raises():
    with pytest.raises(KeyError):
        naming.tier_model("turbo")


def test_standing_labels_and_names():
    assert naming.standing_label("HE", "PM") == "HE_PM"
    assert naming.standing_name("HE_PM") == "he-pm"
    assert naming.standing_name("HE_REVIEW") == "he-review"
    assert naming.tl_name("HE") == "he-tl"
    assert naming.qe_name("HE") == "he-qe"


def test_worker_labels_and_names():
    assert naming.worker_label_prefix("HE", "Sonnet") == "HE_dev-Sonnet-"
    assert naming.worker_label("HE", "Sonnet", 2) == "HE_dev-Sonnet-2"
    assert naming.worker_name("HE", "sonnet", 2) == "he-sonnet-2"


def test_worker_labels_sort_after_standing_roster():
    # The whole point of the lowercase '_dev-' segment: '_' (0x5F) sorts after
    # uppercase letters, so a worker sorts below HE_PM / HE_TL, not next to them.
    assert "HE_PM" < "HE_dev-Sonnet-1"
    assert "HE_TL" < "HE_dev-Opus-1"


def test_next_worker_id():
    labels = [
        "HE_PM", "HE_QE",
        "HE_dev-Sonnet-1", "HE_dev-Sonnet-3",   # gap: 2 missing
        "HE_dev-Opus-1",                          # different tier, ignored
        "AG_dev-Sonnet-9",                        # different prefix, ignored
    ]
    assert naming.next_worker_id(labels, "HE", "Sonnet") == 4   # max(1,3)+1
    assert naming.next_worker_id(labels, "HE", "Opus") == 2
    assert naming.next_worker_id(labels, "HE", "Haiku") == 1    # none yet
    assert naming.next_worker_id([], "HE", "Sonnet") == 1


def test_next_worker_id_counts_orphan_worktrees():
    # An orphaned worktree (branch on disk, workspace gone) must still bump the
    # id, or the next spawn reuses it and `worktree create` collides.
    branches = ["master", "ag/opus-1", "ag/sonnet-2", "he/opus-3"]
    # No matching workspace label, but the branch exists -> skip past it.
    assert naming.next_worker_id([], "AG", "Opus", branches) == 2
    assert naming.next_worker_id([], "AG", "Sonnet", branches) == 3
    assert naming.next_worker_id([], "HE", "Opus", branches) == 4
    # Labels and branches combine; the higher source wins.
    assert naming.next_worker_id(["AG_dev-Opus-5"], "AG", "Opus", branches) == 6
    # A ticket branch (ENG-12) doesn't match the tier pattern -> ignored.
    assert naming.next_worker_id([], "AG", "Opus", ["ENG-12"]) == 1


def test_branch_name():
    assert naming.branch_name("he", "sonnet", 2) == "he/sonnet-2"
    assert naming.branch_name("he", "opus", 1, "HYP-204") == "HYP-204"
    assert naming.branch_name("he", "opus", 1, "ENG-12") == "ENG-12"
    # Not a ticket pattern -> falls back to the work branch.
    assert naming.branch_name("he", "sonnet", 5, "just a hint") == "he/sonnet-5"
    assert naming.branch_name("he", "sonnet", 5, "") == "he/sonnet-5"

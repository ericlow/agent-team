"""Team tests: pure naming (always) + a real-herdr acceptance test (no agents).

The acceptance test is the regression guard the spec calls for: it drives REAL
herdr against a throwaway repo but stubs agent startup, so it checks the node
structure / idempotency / teardown a faked herdr can't — without the cost of
booting Claude. It skips when the herdr server isn't running (e.g. plain CI).
"""

from __future__ import annotations

import os
import subprocess

import pytest

from agentteam import gitutil, herdr, naming, roster, startup


# --- pure naming -------------------------------------------------------------
def test_teamkey_default_and_named():
    assert naming.teamkey("dev+qe") == "dq"
    assert naming.teamkey("dev+qe", "default") == "dq"
    assert naming.teamkey("dev+qe", "foo") == "dq-foo"
    assert naming.teamkey("dev+qe+pm") == "dqp"
    assert naming.teamkey("dev+qe+pm", "bar") == "dqp-bar"


def test_teamkey_lowercases_and_sanitizes_name():
    # herdr agent names (derived from the teamkey) must be lowercase — an uppercase
    # --name produced an invalid agent name and failed every start. Sanitize it.
    assert naming.teamkey("dev+qe", "MAIN") == "dq-main"
    assert naming.teamkey("dev+qe", "Foo Bar!") == "dq-foo-bar"
    assert naming.teamkey("dev+qe", "A/B") == "dq-a-b"
    # and the derived agent name is then valid (lowercase, [a-z0-9_-])
    tk = naming.teamkey("dev+qe", "MAIN")
    name = naming.member_name("he", tk, "dev")
    assert name == "he-dq-main-dev"
    assert __import__("re").fullmatch(r"[a-z][a-z0-9_-]*", name)


def test_teamkey_caps_length_for_valid_agent_names():
    # a long --name overran herdr's 32-char agent-name limit and failed every start
    long = "a-very-long-team-name-that-exceeds-the-limit-by-a-lot"
    tk = naming.teamkey("dev+qe+pm", long)                 # dqp = worst-case abbr
    name = naming.member_name("he", tk, "review")          # review = longest role
    assert len(name) <= 32
    assert __import__("re").fullmatch(r"[a-z][a-z0-9_-]*", name)
    # distinct long names stay distinct after truncation (hash suffix)
    assert naming.teamkey("dev+qe", long) != naming.teamkey("dev+qe", long + "-extra")
    # short names are left untouched
    assert naming.teamkey("dev+qe", "Mixed-Case") == "dq-mixed-case"


def test_mode_roles_reviewer_always_present():
    assert naming.mode_roles("dev+qe") == ["dev", "qe", "review"]
    assert naming.mode_roles("dev+qe+pm") == ["dev", "qe", "review", "pm"]
    # SRE is opt-in (the +sre modes), never in the default compositions
    assert naming.mode_roles("dev+qe+sre") == ["dev", "qe", "review", "sre"]
    assert naming.mode_roles("dev+qe+pm+sre") == ["dev", "qe", "review", "pm", "sre"]


def test_role_model_dev_is_tier_rest_opus():
    assert naming.role_model("dev", "sonnet") == "claude-sonnet-4-6"
    assert naming.role_model("dev", "haiku") == "claude-haiku-4-5-20251001"
    assert naming.role_model("qe", "sonnet") == "claude-opus-4-8"
    assert naming.role_model("review", "haiku") == "claude-opus-4-8"
    assert naming.role_model("pm", "sonnet") == "claude-opus-4-8"
    assert naming.role_model("sre", "sonnet") == "claude-opus-4-8"


def test_team_label_branch_member():
    assert naming.team_label("AG", "dq") == "AG_dq"
    assert naming.team_branch("ag", "dq") == "ag/dq"
    assert naming.team_branch("ag", "dq-foo") == "ag/dq-foo"
    assert naming.member_name("ag", "dq", "dev") == "ag-dq-dev"
    assert naming.member_name("ag", "dqp", "pm") == "ag-dqp-pm"


def test_member_label_dev_plain_others_suffixed():
    assert naming.member_label("AG", "dq", "dev") == "AG_dq"
    assert naming.member_label("AG", "dq", "qe") == "AG_dq_qe"
    assert naming.member_label("AG", "dq", "review") == "AG_dq_review"
    assert naming.member_label("AG", "dq-foo", "pm") == "AG_dq-foo_pm"


def test_member_branch_and_subdir():
    assert naming.member_branch("ag", "dq", "dev") == "ag/dq"
    assert naming.member_branch("ag", "dq", "qe") == "ag/dq-qe"
    assert naming.member_branch("ag", "dq-foo", "review") == "ag/dq-foo-review"
    assert naming.member_subdir("dq", "dev") == "dq"
    assert naming.member_subdir("dq", "qe") == "dq-qe"


def test_parse_member_label_roundtrips_and_rejects():
    # round-trips for every role, including named teams (tk uses '-', role uses '_')
    for tk in ("dq", "dqp", "dq-foo"):
        for role in ("dev", "qe", "review", "pm", "sre"):
            assert naming.parse_member_label("AG", naming.member_label("AG", tk, role)) == (tk, role)
    # rejects non-members: wrong prefix, bare prefix, and the pool worker label
    assert naming.parse_member_label("AG", "ZZ_dq") is None
    assert naming.parse_member_label("AG", "AG_") is None
    assert naming.parse_member_label("AG", "AG_dev-Opus-2") is None


def test_base_role_and_next_member_role():
    assert naming.base_role("dev2") == "dev"
    assert naming.base_role("qe") == "qe"
    assert naming.base_role("review3") == "review"
    assert naming.next_member_role(["dev", "qe", "review"], "dev") == "dev2"
    assert naming.next_member_role(["dev", "dev2", "qe"], "dev") == "dev3"
    assert naming.next_member_role(["dev", "qe", "review"], "sre") == "sre"   # role team lacks -> bare
    assert naming.is_base_role("sre") and not naming.is_base_role("dev2")


def test_role_model_duplicate_keys_off_base():
    assert naming.role_model("dev2", "sonnet") == "claude-sonnet-4-6"         # 2nd dev takes the tier
    assert naming.role_model("qe2", "sonnet") == "claude-opus-4-8"            # 2nd qe still Opus


def test_member_naming_and_parse_for_duplicates():
    assert naming.member_label("AG", "dq", "dev2") == "AG_dq_dev2"
    assert naming.member_branch("ag", "dq", "dev2") == "ag/dq-dev2"
    assert naming.member_subdir("dq", "dev2") == "dq-dev2"
    for tk in ("dq", "dq-foo"):
        for role in ("dev", "dev2", "qe", "qe2", "review", "sre"):
            assert naming.parse_member_label("AG", naming.member_label("AG", tk, role)) == (tk, role)
    assert naming.parse_member_label("AG", "AG_dev-Opus-2") is None           # pool worker still rejected


def test_is_mode():
    assert naming.is_mode("dev+qe")
    assert naming.is_mode("dev+qe+pm")
    assert not naming.is_mode("dev")


# --- clear_stale_worktree safety rails (pure git, no herdr) ------------------
def _initrepo(path):
    os.makedirs(path)
    subprocess.run(["git", "init", "-q", path], check=True)
    subprocess.run(["git", "-C", path, "config", "user.email", "t@t.t"], check=True)
    subprocess.run(["git", "-C", path, "config", "user.name", "t"], check=True)
    subprocess.run(["git", "-C", path, "commit", "-q", "--allow-empty", "-m", "init"],
                   check=True)
    return subprocess.run(["git", "-C", path, "rev-parse", "--abbrev-ref", "HEAD"],
                          capture_output=True, text=True).stdout.strip()


def _has_branch(repo, branch):
    return subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "--quiet", branch],
                          capture_output=True).returncode == 0


def test_clear_stale_clears_empty_orphan_branch(tmp_path):
    repo = str(tmp_path / "r")
    base = _initrepo(repo)
    wt = os.path.join(repo, "worktrees", "dq")
    subprocess.run(["git", "-C", repo, "worktree", "add", "-q", "-b", "x/dq", wt, base],
                   check=True)                         # empty branch at base == true orphan
    assert gitutil.clear_stale_worktree(repo, wt, "x/dq", base) is True
    assert not os.path.isdir(wt)
    assert not _has_branch(repo, "x/dq")


def test_clear_stale_preserves_branch_with_committed_work(tmp_path):
    # the reviewer's data-loss case: a branch carrying the Dev's committed work (its
    # workspace died but the commits survive) must NOT be deleted as if it were orphan.
    repo = str(tmp_path / "r")
    base = _initrepo(repo)
    wt = os.path.join(repo, "worktrees", "dq")
    subprocess.run(["git", "-C", repo, "worktree", "add", "-q", "-b", "x/dq", wt, base],
                   check=True)
    subprocess.run(["git", "-C", wt, "commit", "-q", "--allow-empty", "-m", "precious dev work"],
                   check=True)
    with pytest.raises(gitutil.WorktreeHasWork):
        gitutil.clear_stale_worktree(repo, wt, "x/dq", base)
    # nothing touched: worktree dir and the branch + its commit both survive
    assert os.path.isdir(wt)
    assert _has_branch(repo, "x/dq")


def test_clear_stale_refuses_path_outside_worktrees(tmp_path):
    repo = str(tmp_path / "r")
    base = _initrepo(repo)
    with pytest.raises(ValueError):                    # never operate on the main checkout
        gitutil.clear_stale_worktree(repo, repo, None, base)


def test_ensure_team_rejects_repo_with_no_commits(tmp_path):
    # A freshly git-init'd repo has an unborn HEAD — ensure_team must fail fast with a
    # clear, actionable message, not a deep HerdrError from `git worktree add --base HEAD`
    # ("invalid reference: HEAD"). Fires before any herdr call, so no server needed.
    repo = str(tmp_path / "empty")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    with pytest.raises(RuntimeError, match="no commits"):
        roster.ensure_team(repo, "ZZ", "dev+qe", "sonnet")


def test_is_git_repo(tmp_path):
    # a plain dir is not a repo (so team commands fail cleanly instead of tracebacking
    # on the first herdr/git call); a git-init'd dir is.
    nongit = str(tmp_path / "plain")
    os.makedirs(nongit)
    assert gitutil.is_git_repo(nongit) is False
    repo = str(tmp_path / "r")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    assert gitutil.is_git_repo(repo) is True


def test_friendly_herdr_message():
    # a herdr failure must never reach the user as raw command+JSON: known codes map to
    # a human line, unknown codes show herdr's message without the envelope.
    from agentteam import cli
    lock = herdr.HerdrError(["worktree", "create"], 1,
        '{"error":{"code":"worktree_operation_in_progress","message":"in progress"}}')
    assert cli._friendly_herdr(lock) == cli._HERDR_FRIENDLY["worktree_operation_in_progress"]
    other = herdr.HerdrError(["worktree", "create"], 1,
        '{"error":{"code":"boom","message":"it broke"}}')
    assert cli._friendly_herdr(other) == "team operation failed: it broke"


# --- acceptance (real herdr, no agents) --------------------------------------
def _git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True,
                   capture_output=True, text=True)


@pytest.mark.skipif(not herdr.server_running(), reason="herdr server not running")
def test_team_create_idempotent_teardown(monkeypatch, tmp_path):
    # No Claude agents: stub startup so only the herdr/git structure is built.
    monkeypatch.setattr(startup, "start_worker", lambda *a, **k: True)
    monkeypatch.setattr(startup, "await_ready", lambda *a, **k: True)
    monkeypatch.setattr(startup, "claude_trust", lambda *a, **k: None)
    monkeypatch.setattr(startup, "cd_pane", lambda *a, **k: True)
    monkeypatch.setattr(herdr, "agent_prompt", lambda *a, **k: None)   # SRE self-start kickoff

    repo = str(tmp_path / "accrepo")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")

    pfx = roster.resolve_prefix(repo)
    dev_label = naming.member_label(pfx, "dq", "dev")
    try:
        res = roster.ensure_team(repo, pfx, "dev+qe", "sonnet")
        assert res["created"] is True
        assert res["teamkey"] == "dq"

        # one IN-TREE worktree PER MEMBER (dev + qe + review), each its own dir
        assert os.path.isdir(os.path.join(repo, "worktrees", "dq"))
        assert os.path.isdir(os.path.join(repo, "worktrees", "dq-qe"))
        assert os.path.isdir(os.path.join(repo, "worktrees", "dq-review"))
        # QE's qa/ lives in the QE worktree (its own folder, not the Dev's)
        assert os.path.isfile(os.path.join(repo, "worktrees", "dq-qe", "qa", "CLAUDE.md"))
        # QE planning gate: the test-plan template is seeded, and ONLY the QE is stamped
        assert os.path.isfile(os.path.join(repo, "worktrees", "dq-qe", "qa", "SCENARIOS.md"))
        qe_ws = next(m["ws"] for m in res["members"] if m["role"] == "qe")
        assert (roster._STATE_DIR / qe_ws).read_text() == "qe"
        for m in res["members"]:
            if m["role"] != "qe":                       # v1 is staged to the QE gate only
                assert not (roster._STATE_DIR / m["ws"]).exists()
        # in-tree worktrees hidden via LOCAL exclude (not committed .gitignore)
        excl = os.path.join(repo, ".git", "info", "exclude")
        assert "worktrees/" in open(excl).read()
        assert not os.path.exists(os.path.join(repo, ".gitignore"))

        # the team groups from its member worktrees: one team, three member lines
        ts = roster.teams(repo, pfx)
        assert len(ts) == 1
        assert ts[0]["teamkey"] == "dq"
        assert ts[0]["members"] == ["dev", "qe", "review"]
        assert ts[0]["branch"] == naming.team_branch(pfx.lower(), "dq")
        # each member is its own linked-worktree workspace under the repo anchor
        assert {m["role"] for m in roster._team_worktrees(repo, pfx)} == {"dev", "qe", "review"}

        # idempotent: re-run is a no-op, still exactly one Dev line
        res2 = roster.ensure_team(repo, pfx, "dev+qe", "sonnet")
        assert res2["created"] is False
        assert sum(1 for x in herdr.workspaces() if x.get("label") == dev_label) == 1

        # teardown removes every member worktree + line, and drops the QE's role stamp
        assert roster.remove_team(repo, pfx, "dq") == ["dev", "qe", "review"]
        assert not (roster._STATE_DIR / qe_ws).exists()
        assert roster.teams(repo, pfx) == []
        assert not os.path.isdir(os.path.join(repo, "worktrees", "dq"))
        assert not os.path.isdir(os.path.join(repo, "worktrees", "dq-qe"))
    finally:
        # belt-and-suspenders: drop any workspace still tied to this repo
        rr = os.path.realpath(repo)
        for x in herdr.workspaces():
            wt = x.get("worktree") or {}
            root = wt.get("repo_root") or wt.get("checkout_path") or ""
            if root and os.path.realpath(root) == rr:
                herdr.worktree_remove(x["workspace_id"])
                herdr.workspace_close(x["workspace_id"])


@pytest.mark.skipif(not herdr.server_running(), reason="herdr server not running")
def test_team_dev_qe_sre_adds_opt_in_sre_member(monkeypatch, tmp_path):
    # SRE is opt-in: the +sre mode adds a 4th member line (teamkey 'dqs'), and
    # teardown removes it with the rest. (The default dev+qe has no SRE.)
    monkeypatch.setattr(startup, "start_worker", lambda *a, **k: True)
    monkeypatch.setattr(startup, "await_ready", lambda *a, **k: True)
    monkeypatch.setattr(startup, "claude_trust", lambda *a, **k: None)
    monkeypatch.setattr(startup, "cd_pane", lambda *a, **k: True)
    monkeypatch.setattr(herdr, "agent_prompt", lambda *a, **k: None)   # SRE self-start kickoff

    repo = str(tmp_path / "srerepo")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")

    pfx = roster.resolve_prefix(repo)
    try:
        res = roster.ensure_team(repo, pfx, "dev+qe+sre", "sonnet")
        assert res["created"] is True
        assert res["teamkey"] == "dqs"
        assert {m["role"] for m in res["members"]} == {"dev", "qe", "review", "sre"}
        assert os.path.isdir(os.path.join(repo, "worktrees", "dqs-sre"))
        assert roster.teams(repo, pfx)[0]["members"] == ["dev", "qe", "review", "sre"]
        assert roster.remove_team(repo, pfx, "dqs") == ["dev", "qe", "review", "sre"]
        assert roster.teams(repo, pfx) == []
    finally:
        rr = os.path.realpath(repo)
        for x in herdr.workspaces():
            wt = x.get("worktree") or {}
            root = wt.get("repo_root") or wt.get("checkout_path") or ""
            if root and os.path.realpath(root) == rr:
                herdr.worktree_remove(x["workspace_id"])
                herdr.workspace_close(x["workspace_id"])


@pytest.mark.skipif(not herdr.server_running(), reason="herdr server not running")
def test_ensure_team_rolls_back_on_partial_failure(monkeypatch, tmp_path):
    # All-or-nothing: a member failing mid-create must leave NOTHING — no live agent, no
    # worktree, no dangling branch. Force the qe member to fail by pre-placing a FILE at
    # its worktree path; the dev was already created and must be rolled back.
    monkeypatch.setattr(startup, "start_worker", lambda *a, **k: True)
    monkeypatch.setattr(startup, "await_ready", lambda *a, **k: True)
    monkeypatch.setattr(startup, "claude_trust", lambda *a, **k: None)
    monkeypatch.setattr(startup, "cd_pane", lambda *a, **k: True)
    monkeypatch.setattr(herdr, "agent_prompt", lambda *a, **k: None)

    repo = str(tmp_path / "rbrepo")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    pfx = roster.resolve_prefix(repo)
    os.makedirs(os.path.join(repo, "worktrees"), exist_ok=True)
    with open(os.path.join(repo, "worktrees", "dq-qe"), "w") as f:
        f.write("not a dir\n")                 # qe's slot is a FILE -> qe create fails
    try:
        with pytest.raises(RuntimeError):
            roster.ensure_team(repo, pfx, "dev+qe", "sonnet")
        # rolled back: no team, no dev worktree, no dangling dev/qe member branches
        assert roster.teams(repo, pfx) == []
        assert not os.path.isdir(os.path.join(repo, "worktrees", "dq"))
        assert not _has_branch(repo, naming.member_branch(pfx.lower(), "dq", "dev"))
        assert not _has_branch(repo, naming.member_branch(pfx.lower(), "dq", "qe"))
        # the user's pre-existing file is left untouched
        assert os.path.isfile(os.path.join(repo, "worktrees", "dq-qe"))
    finally:
        roster.remove_team(repo, pfx, "dq")
        rr = os.path.realpath(repo)
        for x in herdr.workspaces():
            wt = x.get("worktree") or {}
            root = wt.get("repo_root") or wt.get("checkout_path") or ""
            if root and os.path.realpath(root) == rr:
                herdr.worktree_remove(x["workspace_id"])
                herdr.workspace_close(x["workspace_id"])


@pytest.mark.skipif(not herdr.server_running(), reason="herdr server not running")
def test_team_add_member(monkeypatch, tmp_path):
    # Add a fresh member to a running team: a duplicate role is numbered (dev -> dev2),
    # a role the team lacks is added bare (sre); teardown removes them all.
    monkeypatch.setattr(startup, "start_worker", lambda *a, **k: True)
    monkeypatch.setattr(startup, "await_ready", lambda *a, **k: True)
    monkeypatch.setattr(startup, "claude_trust", lambda *a, **k: None)
    monkeypatch.setattr(startup, "cd_pane", lambda *a, **k: True)
    monkeypatch.setattr(herdr, "agent_prompt", lambda *a, **k: None)

    repo = str(tmp_path / "addrepo")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    pfx = roster.resolve_prefix(repo)
    try:
        roster.ensure_team(repo, pfx, "dev+qe", "sonnet")
        m = roster.add_member(repo, pfx, "dq", "dev", "sonnet")       # duplicate -> dev2
        assert m["role"] == "dev2"
        assert os.path.isdir(os.path.join(repo, "worktrees", "dq-dev2"))
        assert roster.teams(repo, pfx)[0]["members"] == ["dev", "dev2", "qe", "review"]
        m2 = roster.add_member(repo, pfx, "dq", "sre", "sonnet")      # role the team lacks -> bare
        assert m2["role"] == "sre"
        assert roster.teams(repo, pfx)[0]["members"] == ["dev", "dev2", "qe", "review", "sre"]
        assert roster.remove_team(repo, pfx, "dq") == ["dev", "dev2", "qe", "review", "sre"]
        assert roster.teams(repo, pfx) == []
    finally:
        rr = os.path.realpath(repo)
        for x in herdr.workspaces():
            wt = x.get("worktree") or {}
            root = wt.get("repo_root") or wt.get("checkout_path") or ""
            if root and os.path.realpath(root) == rr:
                herdr.worktree_remove(x["workspace_id"])
                herdr.workspace_close(x["workspace_id"])


@pytest.mark.skipif(not herdr.server_running(), reason="herdr server not running")
def test_team_create_survives_orphan_worktree(monkeypatch, tmp_path):
    # AGE-203: a prior run that died after `git worktree add` but before herdr
    # registered the workspace leaves an orphan worktree+branch. The next create
    # must clear it and succeed, not abort with worktree_create_failed.
    monkeypatch.setattr(startup, "start_worker", lambda *a, **k: True)
    monkeypatch.setattr(startup, "await_ready", lambda *a, **k: True)
    monkeypatch.setattr(startup, "claude_trust", lambda *a, **k: None)
    monkeypatch.setattr(startup, "cd_pane", lambda *a, **k: True)
    monkeypatch.setattr(herdr, "agent_prompt", lambda *a, **k: None)   # SRE self-start kickoff

    repo = str(tmp_path / "orphanrepo")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")

    pfx = roster.resolve_prefix(repo)
    base = subprocess.run(["git", "-C", repo, "rev-parse", "--abbrev-ref", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    # forge the orphan the real bug leaves behind: the Dev worktree + branch on disk,
    # with NO herdr workspace bound to it.
    dev_path = os.path.join(repo, "worktrees", "dq")
    dev_branch = naming.member_branch(pfx.lower(), "dq", "dev")
    _git(repo, "worktree", "add", "-q", "-b", dev_branch, dev_path, base)
    assert os.path.isdir(dev_path)
    assert not roster._live_ws_at(repo, dev_path)   # orphan: no live herdr member

    try:
        res = roster.ensure_team(repo, pfx, "dev+qe", "sonnet")
        # it recovered: full team built instead of aborting on the stale path
        assert res["created"] is True
        assert {m["role"] for m in res["members"]} == {"dev", "qe", "review"}
        assert os.path.isdir(os.path.join(repo, "worktrees", "dq"))
        assert os.path.isdir(os.path.join(repo, "worktrees", "dq-qe"))
        assert len(roster.teams(repo, pfx)) == 1
    finally:
        roster.remove_team(repo, pfx, "dq")
        rr = os.path.realpath(repo)
        for x in herdr.workspaces():
            wt = x.get("worktree") or {}
            root = wt.get("repo_root") or wt.get("checkout_path") or ""
            if root and os.path.realpath(root) == rr:
                herdr.worktree_remove(x["workspace_id"])
                herdr.workspace_close(x["workspace_id"])


@pytest.mark.skipif(not herdr.server_running(), reason="herdr server not running")
def test_team_create_restores_partial_live_team(monkeypatch, tmp_path):
    # AGE-203 (QE P1 follow-up): idempotency keys off the Dev label, so a team with
    # the Dev removed but QE/Reviewer still LIVE looks "down" and gets rebuilt. The
    # live members must be REUSED, not recreated (recreating their path aborts); only
    # the missing Dev is rebuilt.
    monkeypatch.setattr(startup, "start_worker", lambda *a, **k: True)
    monkeypatch.setattr(startup, "await_ready", lambda *a, **k: True)
    monkeypatch.setattr(startup, "claude_trust", lambda *a, **k: None)
    monkeypatch.setattr(startup, "cd_pane", lambda *a, **k: True)
    monkeypatch.setattr(herdr, "agent_prompt", lambda *a, **k: None)   # SRE self-start kickoff

    repo = str(tmp_path / "partialrepo")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")

    pfx = roster.resolve_prefix(repo)
    try:
        res = roster.ensure_team(repo, pfx, "dev+qe", "sonnet")
        assert res["created"] is True
        qe_ws = next(m["ws"] for m in res["members"] if m["role"] == "qe")
        rev_ws = next(m["ws"] for m in res["members"] if m["role"] == "review")

        # tear down ONLY the Dev member (leaves QE + Reviewer live) — the state a user
        # hits by closing the Dev pane and re-running to restore it.
        dev = next(m for m in res["members"] if m["role"] == "dev")
        herdr.worktree_remove(dev["ws"])
        subprocess.run(["git", "-C", repo, "worktree", "prune"], capture_output=True, text=True)
        assert not os.path.isdir(os.path.join(repo, "worktrees", "dq"))
        assert roster._live_ws_at(repo, os.path.join(repo, "worktrees", "dq-qe"))

        # re-run: must NOT abort — rebuild the Dev, reuse the live QE/Reviewer in place
        res2 = roster.ensure_team(repo, pfx, "dev+qe", "sonnet")
        assert res2["created"] is True
        by_role = {m["role"]: m for m in res2["members"]}
        assert by_role["dev"].get("reused") is not True          # rebuilt
        assert by_role["qe"]["reused"] is True                    # reused in place
        assert by_role["review"]["reused"] is True
        # the live members were reused, not recreated: same workspace ids
        assert by_role["qe"]["ws"] == qe_ws
        assert by_role["review"]["ws"] == rev_ws
        assert os.path.isdir(os.path.join(repo, "worktrees", "dq"))   # Dev restored
        assert len(roster.teams(repo, pfx)) == 1
    finally:
        roster.remove_team(repo, pfx, "dq")
        rr = os.path.realpath(repo)
        for x in herdr.workspaces():
            wt = x.get("worktree") or {}
            root = wt.get("repo_root") or wt.get("checkout_path") or ""
            if root and os.path.realpath(root) == rr:
                herdr.worktree_remove(x["workspace_id"])
                herdr.workspace_close(x["workspace_id"])

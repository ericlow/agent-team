#!/usr/bin/env bash
# common.sh — shared helpers for the agent-team scripts (team-up, team-worker).
#
# The team is project-agnostic: it targets whatever git repo you are standing
# in, and labels its agents with a two-letter prefix taken from the project
# folder name (e.g. hyperhat -> HY, cos-orchestrator -> CO). The role prompts
# in roles/ are shared templates; hh_render_role fills in the repo path and the
# concrete teammate agent names for this project at boot.
#
# Paths resolve relative to this file's project root (lib/ -> root), so the
# whole project is relocatable and works when its bin/ is symlinked onto PATH.

_AGENT_TEAM_LIB="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENT_TEAM_ROOT="$(dirname "$_AGENT_TEAM_LIB")"
ROLES_DIR="$AGENT_TEAM_ROOT/roles"
RENDERED_DIR="$AGENT_TEAM_ROOT/.rendered"

# hh_repo — the git root of the current directory, or the current directory
# when it is not inside a repo.
hh_repo() { git -C "$PWD" rev-parse --show-toplevel 2>/dev/null || pwd; }

# hh_server_running — true if the herdr server is up. Captures the status
# output and matches it with a bash regex rather than piping to `grep -q`:
# under `set -o pipefail`, `grep -q` closes the pipe on its first match and the
# SIGPIPE'd `herdr` makes the whole pipeline exit non-zero *even on a match*,
# which intermittently reads as "server not running".
hh_server_running() {
  local s; s="$(herdr status server 2>/dev/null || true)"
  [[ "$s" =~ status:[[:space:]]+running ]]
}

# hh_prefix REPO — the two-letter uppercase label prefix from the folder name.
hh_prefix() {
  local base; base="$(basename "$1")"
  printf '%s' "${base:0:2}" | tr '[:lower:]' '[:upper:]'
}

# hh_base_branch REPO — the repo's default branch: origin/HEAD if known, else
# main or master if present, else the current branch.
hh_base_branch() {
  local r="$1" b
  if b="$(git -C "$r" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null)"; then
    printf '%s' "${b#origin/}"; return
  fi
  local c
  for c in main master; do
    if git -C "$r" show-ref --verify --quiet "refs/heads/$c"; then printf '%s' "$c"; return; fi
  done
  git -C "$r" rev-parse --abbrev-ref HEAD 2>/dev/null || printf 'main'
}

# hh_render_role ROLE REPO PREFIX — fill a shared role template with this
# project's repo path and teammate agent names, write it under RENDERED_DIR,
# and echo the path. Teammate names are <prefix>-pm and <prefix>-tl, lowercased.
hh_render_role() {
  local role="$1" repo="$2" prefix="$3"
  local lc; lc="$(printf '%s' "$prefix" | tr '[:upper:]' '[:lower:]')"
  mkdir -p "$RENDERED_DIR"
  local out="$RENDERED_DIR/${prefix}-${role}.md"
  sed -e "s#{{REPO}}#${repo}#g" \
      -e "s#{{PREFIX}}#${prefix}#g" \
      -e "s#{{PREFIX_LC}}#${lc}#g" \
      -e "s#{{PM}}#${lc}-pm#g" \
      -e "s#{{TL}}#${lc}-tl#g" \
      "$ROLES_DIR/$role.md" > "$out"
  printf '%s' "$out"
}

# ----------------------------------------------------------------------------
# Worker pool helpers (used by team-worker and team-task).
#
# A worker is a developer agent on its own git worktree + herdr workspace,
# labeled via hh_worker_label. The reuse model: finished workers go idle and
# interactive_ready; rather than spawn a fresh worktree per task, team-task
# hands the next task to an idle worker of the same model tier, after resetting
# its worktree to a clean slate.
# ----------------------------------------------------------------------------

# hh_tier TIER -> prints "<model> <ModelWord>" (e.g. "claude-opus-4-8 Opus").
# Nonzero exit on an unknown tier.
hh_tier() {
  case "$1" in
    opus)   printf 'claude-opus-4-8 Opus';;
    sonnet) printf 'claude-sonnet-4-6 Sonnet';;
    haiku)  printf 'claude-haiku-4-5-20251001 Haiku';;
    *) return 1;;
  esac
}

# Worker workspace label. Workers are grouped under a lowercase "_dev-" segment
# so they sort *after* the uppercase standing roster (PREFIX_PM/_TL/_REVIEW) in
# the herdr sidebar instead of adjacent to PREFIX_PM.
hh_worker_label_prefix() { printf '%s_dev-%s-' "$1" "$2"; }        # PREFIX Mp
hh_worker_label()        { printf '%s_dev-%s-%s' "$1" "$2" "$3"; } # PREFIX Mp ID

# hh_tl_name PREFIX -> the TL's herdr agent name (e.g. HE -> he-tl).
hh_tl_name() { printf '%s-tl' "$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')"; }

# hh_next_worker_id PREFIX Mp -> highest existing worker ID for this tier + 1.
hh_next_worker_id() {
  local p; p="$(hh_worker_label_prefix "$1" "$2")"
  local n
  n=$(herdr workspace list 2>/dev/null \
    | jq -r --arg p "$p" '.result.workspaces[].label // empty
        | select(startswith($p)) | ltrimstr($p)' \
    | grep -E '^[0-9]+$' | sort -n | tail -1)
  printf '%s' "$(( ${n:-0} + 1 ))"
}

# hh_agent_field NAME FIELD -> one field of a herdr agent by its agent name.
hh_agent_field() {
  herdr agent list 2>/dev/null \
    | jq -r --arg n "$1" --arg f "$2" '.result.agents[] | select(.name==$n) | .[$f]' \
    | head -1
}

# hh_worktree_path REPO WS -> on-disk path of the worktree backing a workspace.
hh_worktree_path() {
  herdr worktree list --cwd "$1" 2>/dev/null \
    | jq -r --arg w "$2" '.result.worktrees[] | select(.open_workspace_id==$w) | .path' \
    | head -1
}

# hh_claude_trust PATH — pre-accept Claude Code's workspace-trust dialog for a
# path by seeding ~/.claude.json, so a worker launched in a fresh worktree does
# not block on the trust prompt at startup. Best-effort; never fatal.
hh_claude_trust() {
  local path="$1" cfg="$HOME/.claude.json" tmp
  [ -f "$cfg" ] || return 0
  tmp="$(mktemp)" || return 0
  if jq --arg p "$path" '.projects[$p].hasTrustDialogAccepted = true' "$cfg" >"$tmp" 2>/dev/null \
     && [ -s "$tmp" ]; then
    mv "$tmp" "$cfg"
  else
    rm -f "$tmp"
  fi
}

# hh_start_worker NAME PANE MODEL ROLEFILE — launch a developer Claude in a pane,
# retrying the start. A freshly-created worktree pane is sometimes not yet at its
# shell prompt when `herdr agent start` runs, which fails instantly without even
# launching Claude (~40% of first attempts in testing — the "every other spawn"
# failure). herdr refuses fast in that case rather than mis-typing, so a retry
# once the shell is ready is safe and clears it (10/10 with retries). The
# bypass-permissions warning is NOT the cause — it is pre-empted by seeding trust
# (hh_claude_trust), so start boots straight to a ready agent. Returns nonzero
# only if all attempts fail.
hh_start_worker() {
  local name="$1" pane="$2" model="$3" rolefile="${4:-}" try
  local append=()
  [ -n "$rolefile" ] && append=(--append-system-prompt-file "$rolefile")
  for try in 1 2 3; do
    if herdr agent start "$name" --kind claude --pane "$pane" --timeout 120000 -- \
         --model "$model" --dangerously-skip-permissions \
         "${append[@]+"${append[@]}"}" >/dev/null 2>&1; then
      return 0
    fi
    sleep 3
  done
  return 1
}

# hh_await_ready NAME [GRACE_S] — block until the agent is interactive_ready,
# auto-answering the "Bypass Permissions mode" confirmation if it is on screen.
# That warning offers "1. No, exit" / "2. Yes, I accept", so we press 2 then
# Enter. Returns nonzero if the agent never becomes ready within GRACE_S seconds.
# (Trust is handled up front by hh_claude_trust, so we never answer that dialog
# here — its affirmative option differs and a wrong keypress would decline it.)
hh_await_ready() {
  local name="$1" grace="${2:-120}" i=0 screen
  while [ "$i" -lt "$grace" ]; do
    [ "$(hh_agent_field "$name" interactive_ready)" = "true" ] && return 0
    screen="$(herdr agent read "$name" 2>/dev/null | tail -30)"
    if printf '%s' "$screen" | grep -qiE 'bypass permissions|yes, i accept'; then
      herdr agent send-keys "$name" 2 >/dev/null 2>&1 || true
      herdr agent send-keys "$name" Enter >/dev/null 2>&1 || true
    fi
    sleep 1; i=$(( i + 1 ))
  done
  return 1
}

# hh_pool_lines REPO PREFIX -> "Mp|status|ready|name" for every worker whose
# worktree belongs to REPO (one line per worker; empty if the pool is empty).
hh_pool_lines() {
  local repo="$1" prefix="$2" wl al wtl
  wl="$(herdr workspace list 2>/dev/null)"
  al="$(herdr agent list 2>/dev/null)"
  wtl="$(herdr worktree list --cwd "$repo" 2>/dev/null)"
  printf '%s' "$wl" \
    | jq -r --arg p "${prefix}_dev-" '.result.workspaces[]|select(.label|startswith($p))|.label' \
    | while IFS= read -r lbl; do
        [ -n "$lbl" ] || continue
        local ws path mp status ready name
        ws="$(printf '%s' "$wl"  | jq -r --arg l "$lbl" '.result.workspaces[]|select(.label==$l)|.workspace_id' | head -1)"
        path="$(printf '%s' "$wtl" | jq -r --arg w "$ws" '.result.worktrees[]|select(.open_workspace_id==$w)|.path' | head -1)"
        [ -n "$path" ] || continue
        mp="${lbl#"${prefix}_dev-"}"; mp="${mp%%-*}"
        status="$(printf '%s' "$al" | jq -r --arg w "$ws" '.result.agents[]|select(.workspace_id==$w)|.agent_status' | head -1)"
        ready="$(printf '%s' "$al"  | jq -r --arg w "$ws" '.result.agents[]|select(.workspace_id==$w)|.interactive_ready' | head -1)"
        name="$(printf '%s' "$al"  | jq -r --arg w "$ws" '.result.agents[]|select(.workspace_id==$w)|.name' | head -1)"
        printf '%s|%s|%s|%s\n' "$mp" "$status" "$ready" "$name"
      done
}

# hh_pool_summary REPO PREFIX — one line per tier: how many workers are free
# (idle + interactive_ready) vs busy. Printed to stderr by team-task/team-pool
# so the TL can see tier availability before delegating.
hh_pool_summary() {
  local lines; lines="$(hh_pool_lines "$1" "$2")"
  local mp free busy
  for mp in Opus Sonnet Haiku; do
    free="$(printf '%s\n' "$lines"  | awk -F'|' -v m="$mp" '$1==m && $2=="idle" && $3=="true"' | grep -c . || true)"
    busy="$(printf '%s\n' "$lines"  | awk -F'|' -v m="$mp" '$1==m && !($2=="idle" && $3=="true")' | grep -c . || true)"
    printf '  %-6s %s free, %s busy\n' "$mp" "$free" "$busy"
  done
}

# hh_deliver NAME TASK — submit the task prompt to a ready agent (no-op if empty).
hh_deliver() {
  [ -n "${2:-}" ] || return 0
  herdr agent prompt "$1" "$2" >/dev/null 2>&1
}

# hh_backstop NAME TL [TIMEOUT_MS] — start team-watch in the background so the TL
# is notified when the worker finishes even if it goes silent. Detached (nohup),
# logged, and it pings the TL agent on completion.
hh_backstop() {
  local name="$1" tl="$2" timeout="${3:-1800000}"
  local dir="$HOME/.local/state/agent-team/watch"; mkdir -p "$dir"
  local log="$dir/$name.log"
  nohup "$AGENT_TEAM_ROOT/bin/team-watch" "$name" "$timeout" --notify "$tl" >"$log" 2>&1 &
  disown 2>/dev/null || true
  printf '  backstop running (pid %s) — log %s ; read worker: herdr agent read %s\n' \
    "$!" "$log" "$name" >&2
}

# hh_clean_worktree PATH BASE BRANCH — bring a reused worktree to a clean slate:
# fetch, hard-reset to the base branch (the worker's prior branch is already
# merged, so this fast-forwards), drop any stray files, then start BRANCH fresh.
hh_clean_worktree() {
  local path="$1" base="$2" branch="$3" baseref="$2"
  git -C "$path" fetch --quiet --all 2>/dev/null || true
  git -C "$path" rev-parse --verify --quiet "origin/$base" >/dev/null 2>&1 && baseref="origin/$base"
  git -C "$path" reset --hard "$baseref" --quiet 2>/dev/null || true
  git -C "$path" clean -fdq 2>/dev/null || true
  git -C "$path" checkout -B "$branch" "$baseref" --quiet 2>/dev/null || true
}

# hh_find_idle_worker REPO PREFIX Mp -> "name|ws|pane|path|id" of an idle,
# interactive_ready worker of this tier whose worktree belongs to REPO (so two
# repos that share a 2-letter prefix never hand each other's workers out).
# Nonzero exit when none is free.
hh_find_idle_worker() {
  local repo="$1" prefix="$2" mp="$3"
  local wl al wtl labels lbl ws path status ready name pane id
  wl="$(herdr workspace list 2>/dev/null)"
  al="$(herdr agent list 2>/dev/null)"
  wtl="$(herdr worktree list --cwd "$repo" 2>/dev/null)"
  labels="$(printf '%s' "$wl" \
    | jq -r --arg p "$(hh_worker_label_prefix "$prefix" "$mp")" \
        '.result.workspaces[] | select(.label|startswith($p)) | .label')"
  while IFS= read -r lbl; do
    [ -n "$lbl" ] || continue
    ws="$(printf '%s' "$wl"  | jq -r --arg l "$lbl" '.result.workspaces[]|select(.label==$l)|.workspace_id' | head -1)"
    path="$(printf '%s' "$wtl" | jq -r --arg w "$ws" '.result.worktrees[]|select(.open_workspace_id==$w)|.path' | head -1)"
    [ -n "$path" ] || continue   # not a worktree of this repo
    status="$(printf '%s' "$al" | jq -r --arg w "$ws" '.result.agents[]|select(.workspace_id==$w)|.agent_status' | head -1)"
    ready="$(printf '%s' "$al"  | jq -r --arg w "$ws" '.result.agents[]|select(.workspace_id==$w)|.interactive_ready' | head -1)"
    [ "$status" = "idle" ] && [ "$ready" = "true" ] || continue
    name="$(printf '%s' "$al" | jq -r --arg w "$ws" '.result.agents[]|select(.workspace_id==$w)|.name' | head -1)"
    pane="$(printf '%s' "$al" | jq -r --arg w "$ws" '.result.agents[]|select(.workspace_id==$w)|.pane_id' | head -1)"
    id="${lbl##*-}"
    printf '%s|%s|%s|%s|%s\n' "$name" "$ws" "$pane" "$path" "$id"
    return 0
  done <<EOF
$labels
EOF
  return 1
}

# ----------------------------------------------------------------------------
# Standing-agent + QE boot helpers (used by team-up, team-dev-qe, team-pm-dev-qe).
# ----------------------------------------------------------------------------

# hh_ws_field LABEL JQEXPR -> one field of the herdr workspace with that label.
hh_ws_field() {
  herdr workspace list | jq -r --arg l "$1" ".result.workspaces[] | select(.label==\$l) | $2" | head -1
}

# hh_ensure_standing LABEL MODEL ROLE REPO PREFIX — ensure a standing agent
# (PM/TL/REVIEW) exists in the repo checkout with its role appended. Idempotent:
# a running agent is left alone. Returns nonzero if it had to start one and failed.
hh_ensure_standing() {
  local label="$1" model="$2" role="$3" repo="$4" prefix="$5"
  local name; name="$(printf '%s' "$label" | tr 'A-Z' 'a-z' | tr '_' '-')"
  local ws status pane create
  ws="$(hh_ws_field "$label" '.workspace_id')"
  if [ -n "$ws" ]; then
    status="$(hh_ws_field "$label" '.agent_status')"
    case "$status" in
      idle|working|blocked|done) echo "• $label already up ($status) in $ws"; return 0;;
    esac
    pane="$(herdr pane list --workspace "$ws" | jq -r '.result.panes[0].pane_id')"
    echo "• $label exists ($ws) with no agent — starting $model"
  else
    create="$(herdr workspace create --cwd "$repo" --label "$label" --no-focus)"
    pane="$(printf '%s' "$create" | jq -r '
      .result.root_pane.pane_id // .result.root_pane // .result.pane.pane_id // .result.pane // empty')"
    echo "• created $label — starting $model"
  fi
  [ -n "$pane" ] || { echo "  ! could not resolve a pane for $label" >&2; return 1; }
  local rolefile; rolefile="$(hh_render_role "$role" "$repo" "$prefix")"
  if herdr agent start "$name" --kind claude --pane "$pane" --timeout 120000 -- \
       --model "$model" --append-system-prompt-file "$rolefile" >/dev/null; then
    echo "  started $name"
  else
    echo "  ! $name failed to start — inspect the pane: herdr pane read $pane" >&2
    return 1
  fi
}

# hh_qa_setup REPO PREFIX -> prepare and echo <repo>/qa/ for the QE agent:
# create it, render roles/qe.md into qa/CLAUDE.md (QE's scoped instructions,
# auto-loaded because QE's cwd is qa/), and symlink the project's .env for DB
# credentials. The dir deliberately holds no source — that is the isolation;
# feature-specific black-box tools are dropped in here by the developer.
hh_qa_setup() {
  local repo="$1" prefix="$2" lc qa
  lc="$(printf '%s' "$prefix" | tr '[:upper:]' '[:lower:]')"
  qa="$repo/qa"
  mkdir -p "$qa"
  sed -e "s#{{REPO}}#${repo}#g" \
      -e "s#{{PREFIX}}#${prefix}#g" \
      -e "s#{{PREFIX_LC}}#${lc}#g" \
      -e "s#{{PM}}#${lc}-pm#g" \
      -e "s#{{TL}}#${lc}-tl#g" \
      "$ROLES_DIR/qe.md" > "$qa/CLAUDE.md"
  [ -e "$qa/.env" ] || { [ -e "$repo/.env" ] && ln -s ../.env "$qa/.env" 2>/dev/null; }
  printf '%s' "$qa"
}

# hh_ensure_qe REPO PREFIX — ensure the adversarial QE agent is up, rooted in
# <repo>/qa/ so it loads qa/CLAUDE.md and has no ambient source. Sonnet; runs
# with permissions bypassed (via hh_start_worker) so it can execute verification
# tools unattended; no role is appended — qa/CLAUDE.md is the single source of
# truth. Idempotent.
hh_ensure_qe() {
  local repo="$1" prefix="$2"
  local label="${prefix}_QE" name qa ws status pane create
  name="$(printf '%s' "$prefix" | tr '[:upper:]' '[:lower:]')-qe"
  qa="$(hh_qa_setup "$repo" "$prefix")"
  ws="$(hh_ws_field "$label" '.workspace_id')"
  if [ -n "$ws" ]; then
    status="$(hh_ws_field "$label" '.agent_status')"
    case "$status" in
      idle|working|blocked|done) echo "• $label already up ($status) in $ws"; return 0;;
    esac
    pane="$(herdr pane list --workspace "$ws" | jq -r '.result.panes[0].pane_id')"
    echo "• $label exists ($ws) with no agent — starting QE"
  else
    create="$(herdr workspace create --cwd "$qa" --label "$label" --no-focus)"
    pane="$(printf '%s' "$create" | jq -r '
      .result.root_pane.pane_id // .result.root_pane // .result.pane.pane_id // .result.pane // empty')"
    echo "• created $label (cwd $qa) — starting QE"
  fi
  [ -n "$pane" ] || { echo "  ! could not resolve a pane for $label" >&2; return 1; }
  hh_claude_trust "$qa"
  if hh_start_worker "$name" "$pane" "claude-sonnet-4-6" ""; then
    echo "  started $name (adversarial QE, Sonnet, rooted in qa/)"
  else
    echo "  ! $name failed to start — inspect the pane: herdr pane read $pane" >&2
    return 1
  fi
}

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

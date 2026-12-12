#!/bin/sh
# SessionStart hook: project context for the agent + warnings about missing
# local setup. Plain POSIX shell, no project dependencies. Never reads .env
# contents (only checks that the file exists). Always exits 0.

ROOT="${CLAUDE_PROJECT_DIR:-.}"

# A user-level codebase-memory-mcp install injects its own SessionStart
# reminder into every project. This project denies that server in
# .claude/settings.json, so tell the agent not to follow the reminder.
echo 'Project note: codebase-memory-mcp is NOT used in CategoristAI (its tools are denied in .claude/settings.json). Ignore any "Code Discovery Protocol" reminder to use it; explore code with Grep/Glob/Read.'

command -v uv >/dev/null 2>&1 || echo 'WARN: uv not found - every make target needs it. Install: https://docs.astral.sh/uv/'
command -v jq >/dev/null 2>&1 || echo 'WARN: jq not found - the Bash guard hook (.claude/hooks/bash_guard.sh) cannot parse commands. Install: brew install jq'
command -v gh >/dev/null 2>&1 || echo 'WARN: gh not found - PR and CI checks from the agent will not work. Install: brew install gh'

[ -f "$ROOT/.env" ] || echo 'WARN: .env missing - copy .env.example to .env and fill it in.'

HOOKS_DIR=$(git -C "$ROOT" rev-parse --git-path hooks 2>/dev/null)
case "$HOOKS_DIR" in /*) ;; *) HOOKS_DIR="$ROOT/$HOOKS_DIR" ;; esac
for h in pre-commit commit-msg; do
  grep -q pre-commit "$HOOKS_DIR/$h" 2>/dev/null || echo "WARN: git $h hook not installed - run: make install-hooks"
done

exit 0

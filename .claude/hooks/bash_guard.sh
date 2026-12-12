#!/bin/sh
# PreToolUse hook (matcher Bash). Project policy that must hold in every
# permission mode, auto mode included (settings.json "ask" rules are not
# enforced in auto mode; a hook decision is):
#   1. git:  deny force-push, push to main, --no-verify on push/commit.
#            A plain commit/push passes without a prompt: the agent runs it
#            only on the user's explicit request (CLAUDE.md), and that request
#            is the approval.
#   2. .env: deny shell commands that read .env (or .env.<x>), except the
#            .env.example template.
#   3. gh:   deny merging a PR and DELETE through gh api; ask on other gh api
#            writes and on editing/closing/commenting PRs and issues. Opening a
#            PR passes without a prompt, like commit/push: it runs only on the
#            user's explicit request.
# Plain POSIX shell, needs jq. Always exits 0.

CMD=$(jq -r '.tool_input.command // ""' 2>/dev/null || cat)

decide() { # $1 = deny|ask, $2 = reason
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"%s","permissionDecisionReason":"%s (.claude/hooks/bash_guard.sh)"}}\n' "$1" "$2"
  exit 0
}

has() { printf '%s' "$CMD" | grep -qE -- "$1"; }
has_i() { printf '%s' "$CMD" | grep -qiE -- "$1"; }

W='(^|[[:space:];&|(])'   # start of a command word

# 1. git
if has "${W}git[[:space:]]+push([[:space:]]|$)"; then
  has '[[:space:]](--force|--force-with-lease|--force-if-includes|-f)([[:space:]=]|$)' && decide deny "git push --force is blocked by project policy"
  has '[[:space:]]\+[^[:space:]]' && decide deny "git push with a +refspec (force) is blocked by project policy"
  has '[[:space:]:]main([[:space:]]|$)' && decide deny "git push to main is blocked - push a branch and open a PR"
  has '[[:space:]]--no-verify([[:space:]]|$)' && decide deny "git push --no-verify is blocked by project policy"
fi
if has "${W}git[[:space:]]+commit([[:space:]]|$)"; then
  has '[[:space:]](--no-verify|-n)([[:space:]]|$)' && decide deny "git commit --no-verify is blocked: it skips ruff and gitlint"
fi

# 2. .env reads (the .env.example template is fine)
STRIPPED=$(printf '%s' "$CMD" | sed 's/\.env\.example//g')
if printf '%s' "$STRIPPED" | grep -qE '(^|[^A-Za-z0-9_])\.env([^A-Za-z0-9_]|$)'; then
  if printf '%s' "$STRIPPED" | grep -qE "${W}(cat|less|more|head|tail|bat|rg|grep|egrep|fgrep|sed|awk|cut|sort|uniq|tr|xxd|od|strings|base64|jq|cp|mv|tee|diff|source|\.|python3?|node|perl|ruby|env)([[:space:]]|$)"; then
    decide deny "reading .env from the shell is blocked: secrets must not enter the transcript"
  fi
fi

# 3. gh
if has "${W}gh[[:space:]]+pr[[:space:]]+merge([[:space:]]|$)"; then
  decide deny "merging a PR is blocked: a human merges"
fi
if has "${W}gh[[:space:]]+api([[:space:]]|$)"; then
  M='(--method[[:space:]=]+|-X[[:space:]=]*)["'"'"'\\]*'
  has_i "${M}delete([^a-z]|$)" && decide deny "gh api DELETE is blocked by project policy"
  has '/pulls/[0-9]+/merge([^a-z_]|$)' && decide deny "merging a PR through gh api is blocked: a human merges"
  has_i "${M}(post|put|patch)([^a-z]|$)" && decide ask "gh api write (non-GET) changes GitHub objects - confirm"
  has '[[:space:]](-f|-F|--field|--raw-field|--input)([[:space:]=]|$)' && decide ask "gh api with fields/input sends a POST - confirm"
fi
if has "${W}gh[[:space:]]+pr[[:space:]]+(edit|close|reopen|comment|review)([[:space:]]|$)" \
  || has "${W}gh[[:space:]]+issue[[:space:]]+(create|edit|close|reopen|comment)([[:space:]]|$)"; then
  decide ask "gh writes to GitHub - confirm"
fi

exit 0

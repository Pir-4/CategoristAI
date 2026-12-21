#!/bin/sh
# PreToolUse hook (matcher Bash). Project policy that must hold in every
# permission mode, auto mode included (settings.json "ask" rules are not
# enforced in auto mode; a hook decision is):
#   1. git:  deny force-push, push to main, --no-verify on push/commit.
#            A plain commit/push passes without a prompt: the agent runs it
#            only on the user's explicit request (AGENTS.md), and that request
#            is the approval.
#   2. .env: deny shell commands that read .env (or .env.<x>), except the
#            .env.example template.
#   3. gh:   deny merging a PR and DELETE through gh api; ask on other gh api
#            writes and on editing/closing/commenting PRs and issues. Opening a
#            PR passes without a prompt, like commit/push: it runs only on the
#            user's explicit request.
#   4. rm:   settings.json allows "rm .scratch/probe/*" (agent probe files);
#            a glob prefix match would also pass "rm .scratch/probe/../../app"
#            or "rm .scratch/probe/x app/main.py", so every path argument must
#            stay inside .scratch/probe/ with no "..".
#   5. curl: allow a single curl whose every URL is localhost/127.0.0.1 (the
#            dev server), optionally piped into jq; anything else asks. A
#            settings.json glob cannot express "all URLs are local".
#   6. private statements: deny shell commands that read, list, copy or move
#            anything under a test_data/private/ directory (at any depth:
#            today backend/tests/test_data/private/). settings.json denies the
#            Read tool there; this closes the shell. The tests and
#            `make golden` that read them by design do not name the path and
#            pass; git check-ignore / git status name it without reading.
# Plain POSIX shell, needs jq. Always exits 0.

CMD=$(jq -r '.tool_input.command // ""' 2>/dev/null || cat)

decide() { # $1 = deny|ask, $2 = reason
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"%s","permissionDecisionReason":"%s (.claude/hooks/bash_guard.sh)"}}\n' "$1" "$2"
  exit 0
}

has() { printf '%s' "$CMD" | grep -qE -- "$1"; }
has_i() { printf '%s' "$CMD" | grep -qiE -- "$1"; }

W='(^|[[:space:];&|(])'   # start of a command word

# Commands that read, print or copy a file's contents: what rules 2 and 6 both
# refuse to run on a protected path. One list, so the two rules cannot drift.
READERS='cat|less|more|head|tail|bat|nl|rg|grep|egrep|fgrep|sed|awk|cut|sort|uniq|tr|xxd|od|hexdump|strings|base64|jq|cp|mv|rsync|scp|tar|zip|gzip|open|tee|diff|source|\.|python3?|node|perl|ruby'
# Commands that list or describe a directory's files: rule 6 only, because the
# private statements' file names are private too.
LISTERS='ls|tree|find|fd|file|stat|du|wc'

# 1. git
# The flag checks look only at the git command itself, from "git push" /
# "git commit" up to the next ; & | or ), so "git push && gh pr create --base
# main" is not read as a push to main. A separator inside quotes would cut the
# segment short and hide the arguments after it, so when the cut-off text has
# an unbalanced quote the check falls back to the whole command (errs towards
# deny, as before).
git_seg() { # $1 = push|commit
  SEG=$(printf '%s\n' "$CMD" | grep -oE "git[[:space:]]+$1([[:space:]][^;&|)]*)?")
  DQ=$(printf '%s' "$SEG" | tr -cd '"' | wc -c | tr -d ' ')
  SQ=$(printf '%s' "$SEG" | tr -cd "'" | wc -c | tr -d ' ')
  if [ $((DQ % 2)) -ne 0 ] || [ $((SQ % 2)) -ne 0 ]; then SEG=$CMD; fi
}
seg_has() { printf '%s' "$SEG" | grep -qE -- "$1"; }

if has "${W}git[[:space:]]+push([[:space:]]|$)"; then
  git_seg push
  seg_has '[[:space:]](--force|--force-with-lease|--force-if-includes|-f)([[:space:]=]|$)' && decide deny "git push --force is blocked by project policy"
  seg_has '[[:space:]]\+[^[:space:]]' && decide deny "git push with a +refspec (force) is blocked by project policy"
  seg_has '[[:space:]:]main([[:space:]]|$)' && decide deny "git push to main is blocked - push a branch and open a PR"
  seg_has '[[:space:]]--no-verify([[:space:]]|$)' && decide deny "git push --no-verify is blocked by project policy"
fi
if has "${W}git[[:space:]]+commit([[:space:]]|$)"; then
  git_seg commit
  seg_has '[[:space:]](--no-verify|-n)([[:space:]]|$)' && decide deny "git commit --no-verify is blocked: it skips ruff and gitlint"
fi

# 2. .env reads (the .env.example template is fine)
STRIPPED=$(printf '%s' "$CMD" | sed 's/\.env\.example//g')
if printf '%s' "$STRIPPED" | grep -qE '(^|[^A-Za-z0-9_])\.env([^A-Za-z0-9_]|$)'; then
  if printf '%s' "$STRIPPED" | grep -qE "${W}(${READERS}|env)([[:space:]]|$)"; then
    decide deny "reading .env from the shell is blocked: secrets must not enter the transcript"
  fi
fi

# 6. The owner's real statements (checked early: a compound command that also
#    matches rules 3-5 must not slip past this one).
if has 'test_data/private'; then
  if has "${W}(${READERS}|${LISTERS})([[:space:]]|$)"; then
    decide deny "reading, listing or copying the private statements from the shell is blocked: use the tests or make golden"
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

# Any shell metacharacter or newline means a compound command: rules 4-5 only
# ever reason about one simple command.
NL=$(printf '%s' "$CMD" | wc -l | tr -d ' ')
is_simple() { [ "$NL" = 0 ] && ! printf '%s' "$1" | grep -qE '[;&|`$<>(){}]'; }

# 4. rm inside .scratch/probe/
if printf '%s' "$CMD" | grep -qE '^[[:space:]]*rm[[:space:]]' && has '\.scratch/probe'; then
  is_simple "$CMD" || decide ask "rm in a compound command - confirm"
  for a in $(printf '%s' "$CMD" | sed -E 's/^[[:space:]]*rm[[:space:]]+//'); do
    case "$a" in
      -*) ;;
      *..*) decide deny "rm path with '..' is blocked: probe cleanup stays inside .scratch/probe/" ;;
      .scratch/probe/?*) ;;
      *) decide ask "rm touches a path outside .scratch/probe/ - confirm" ;;
    esac
  done
fi

# 5. curl to the local dev server only
if printf '%s' "$CMD" | grep -qE '^[[:space:]]*curl[[:space:]]'; then
  # One trailing "| jq <filter>" is fine; strip it before the simplicity check.
  CURL=$(printf '%s' "$CMD" | sed -E 's/[[:space:]]*\|[[:space:]]*jq([[:space:]]+[^;&|`$<>(){}]*)?$//')
  is_simple "$CURL" || exit 0
  # The host must end right there (port, path, quote or end of argument):
  # otherwise 127.0.0.1.evil.com and localhost@evil.com would pass.
  LOCAL="['\"]?https?://(localhost|127\\.0\\.0\\.1)(:[0-9]+)?(/[^[:space:]'\"]*)?(['\"]|[[:space:]]|\$)"
  printf '%s' "$CURL" | grep -qE "$LOCAL" || exit 0
  REST=$(printf '%s' "$CURL" | sed -E "s#$LOCAL# #g")
  printf '%s' "$REST" | grep -qE '://' && exit 0
  # Schemeless hosts, config files and --next can smuggle in another target.
  printf '%s' "$REST" | grep -qE '(^|[[:space:]])(-K|--config|--next|-:|--connect-to|--resolve)([[:space:]=]|$)' && exit 0
  printf '%s' "$REST" | grep -qE "(^|[[:space:]])['\"]?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}([:/'\"[:space:]]|$)" && exit 0
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"allow","permissionDecisionReason":"curl to the local dev server only (.claude/hooks/bash_guard.sh)"}}\n'
  exit 0
fi

exit 0

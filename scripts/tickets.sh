#!/bin/sh
# List local tickets (.scratch/<feature>/issues/NN-*.md) as a table:
# feature, number, status, acceptance items ticked/total, blockers, title.
# Conventions: docs/agents/issue-tracker.md. Usage: scripts/tickets.sh [feature]
# Plain POSIX sh + awk. Exits 0 with a note when there are no tickets.

ROOT=$(cd "$(dirname "$0")/.." && pwd)
FEATURE=${1:-*}

set -- "$ROOT"/.scratch/$FEATURE/issues/*.md
if [ ! -e "$1" ]; then
  echo "No tickets under .scratch/${FEATURE}/issues/"
  exit 0
fi

awk '
  function flush() {
    if (file == "") return
    if (status == "") status = "-"
    if (blocked == "") blocked = "-"
    printf "%-12s %-3s %-16s %5s  %-10s %s\n", feature, num, status, done "/" total, blocked, title
  }
  FNR == 1 {
    flush()
    file = FILENAME
    n = split(FILENAME, parts, "/")
    feature = parts[n - 2]
    num = substr(parts[n], 1, 2)
    title = ""; status = ""; blocked = ""; done = 0; total = 0
  }
  /^# / && title == "" { title = $0; sub(/^# [0-9]+: */, "", title) }
  /^\*\*Status:\*\*/ { status = $0; sub(/^\*\*Status:\*\* */, "", status) }
  /^\*\*Blocked by:\*\*/ {
    blocked = $0; sub(/^\*\*Blocked by:\*\* */, "", blocked)
    if (blocked ~ /^None/) blocked = "-"
  }
  /^- \[[ xX]\]/ { total++ }
  /^- \[[xX]\]/ { done++ }
  END { flush() }
' "$@" | {
  printf "%-12s %-3s %-16s %5s  %-10s %s\n" FEATURE NN STATUS ITEMS BLOCKED TITLE
  cat
}

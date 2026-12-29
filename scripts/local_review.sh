#!/bin/bash
# Runs the Claude review (UPDATE_INSTRUCTIONS.md parts B, C and D) on this Mac and pushes
# the result to GitHub. Uses Claude Code logged in with your Claude account and your
# own git credentials: no API key and no GitHub app needed.
#
#   scripts/local_review.sh install     schedule it (macOS launchd) at 09:07, 13:07 and
#                                       18:07. Each slot works only if there is something
#                                       to do. A slot missed while the Mac sleeps starts
#                                       on wake.
#   scripts/local_review.sh uninstall   stop the daily runs
#   scripts/local_review.sh             run once now
#
# Each run: save work an interrupted run left behind; git pull; review papers if more
# than 20 wait; recheck up to 40 listed genes (summarize.py --todo); write the weekly
# report if none was written in the last 6 days or it is Monday; commit and push.
# If the run is interrupted (no network, Mac asleep), the next slot saves the partial
# work and continues.
# Log: ~/Library/Logs/ecoli-yome-review.log
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="org.ecoli-yome.review"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/ecoli-yome-review.log"

case "${1:-run}" in
install)
  command -v claude >/dev/null || { echo "Claude Code not found: install it and log in first (run 'claude' once)."; exit 1; }
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$REPO/scripts/local_review.sh</string></array>
  <key>StartCalendarInterval</key><array>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>7</integer></dict>
    <dict><key>Hour</key><integer>13</integer><key>Minute</key><integer>7</integer></dict>
    <dict><key>Hour</key><integer>18</integer><key>Minute</key><integer>7</integer></dict>
  </array>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATH</string></dict>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
EOF
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
  echo "Installed: runs at 09:07, 13:07 and 18:07. Log: $LOG"
  exit 0 ;;
uninstall)
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Uninstalled."
  exit 0 ;;
esac

cd "$REPO"
echo "=== $(date '+%F %T') ==="
# Right after wake the network may not be up yet: wait up to 10 minutes for GitHub.
for i in $(seq 1 20); do
  git ls-remote --heads origin >/dev/null 2>&1 && break
  [ "$i" = 20 ] && { echo "GitHub not reachable for 10 minutes; will try again at the next slot."; exit 1; }
  sleep 30
done

# Save what an interrupted run left behind (e.g. the Mac slept mid-run): commit it if
# it passes validation, otherwise put it aside in the git stash so it cannot block runs.
save_work() {   # $1 = commit message
  git diff --quiet -- data docs reports && return 0
  if python3 scripts/summarize.py >/dev/null; then
    git add data docs reports
    git commit --quiet -m "$1"
    echo "Committed: $1"
  else
    git stash push --quiet -m "review leftovers failing validation $(date '+%F %H:%M')" -- data docs reports
    echo "Leftover changes failed validation; moved to the git stash (git stash list)."
  fi
}
# Pull from GitHub. The GitHub scans and this job both rewrite the files that
# summarize.py generates, so conflicts there are resolved by regenerating them; a
# conflict anywhere else stops the sync (and is reported in the log).
GENERATED='^(data/genes\.tsv|data/history\.tsv|docs/data\.json|docs/evidence\.json)$'
sync() {
  git pull --rebase --autostash --quiet && return 0
  for i in 1 2 3 4 5 6 7 8 9 10; do
    [ -d .git/rebase-merge ] || [ -d .git/rebase-apply ] || return 0
    conflicted=$(git diff --name-only --diff-filter=U)
    other=$(echo "$conflicted" | grep -v -E "$GENERATED" || true)
    if [ -z "$conflicted" ] || [ -n "$other" ]; then
      echo "Pull stopped on a conflict that needs a person: ${other:-unknown}. Aborting this sync."
      git rebase --abort; return 1
    fi
    git checkout --theirs -- $conflicted
    python3 scripts/summarize.py >/dev/null
    git add data docs
    GIT_EDITOR=true git rebase --continue >/dev/null 2>&1 || true
  done
  echo "Pull did not finish after resolving conflicts; aborting this sync."
  git rebase --abort; return 1
}
save_work "Partial review recovered $(date +%F)"
sync

backlog=$(python3 scripts/summarize.py --backlog)
todo=$(python3 scripts/summarize.py --todo-count)
today=$(date +%F)
# The weekly report is due on Mondays, or on the first run after a missed Monday:
# whenever no report has been written in the last 6 days.
last_report=$(ls reports/20*.md 2>/dev/null | sed 's#.*/##; s#\.md##' | sort | tail -1)
report_due=no
if [ -z "$last_report" ] || [ "$(python3 -c "import datetime as d;print((d.date.today()-d.date.fromisoformat('$last_report'[:10])).days)")" -ge 7 ] \
   || { [ "$(date +%u)" = 1 ] && [ "$last_report" != "$today" ]; }; then report_due=yes; fi
parts=()
if [ "$report_due" = yes ] || [ "$backlog" -gt 20 ]; then parts+=("part B (review procedure, up to 150 papers)"); fi
if [ "$todo" -gt 0 ]; then parts+=("part D (recheck of classifications, up to 40 genes)"); fi
if [ ${#parts[@]} -eq 0 ] && [ "$report_due" = no ]; then
  echo "$backlog papers waiting, $todo genes to recheck; nothing to do."
  exit 0
fi
if [ "$report_due" = yes ]; then
  parts+=("part C (weekly report)"); msg="Weekly update $today"
else
  parts+=("do not write a report"); msg="Daily review $today"
fi
task=$(IFS=';'; echo "${parts[*]}" | sed 's/;/, then /g')
echo "$backlog papers waiting, $todo genes to recheck; running Claude: $task"
# Unattended run: the session ends when Claude's turn ends, so no background helper
# agents (their results would be lost); Claude must finish the whole task itself.
# caffeinate keeps the Mac awake while Claude works (on battery with the lid closed
# it may still sleep; then the next slot saves the partial work and continues).
set +e
caffeinate -is claude -p "Carry out UPDATE_INSTRUCTIONS.md in this repository: $task. Skip part A (the scans run on GitHub). Do all the work yourself in this session: do not start subagents or background tasks, and do not end your turn until every listed paper and gene in scope is done and summarize.py has run. Apply the Rules section of UPDATE_INSTRUCTIONS.md exactly and never edit UPDATE_INSTRUCTIONS.md, README.md or anything in scripts/. Do not commit or push; this script does that." \
  --permission-mode acceptEdits \
  --disallowedTools "Task,Agent" \
  --allowedTools "Bash(python3:*),Bash(python:*),Bash(curl:*),Bash(git status:*),Bash(git diff:*),Read,Write,Edit,Glob,Grep,WebFetch" \
  --max-turns 800
rc=$?
set -e
[ $rc -ne 0 ] && echo "Claude stopped early (exit $rc); saving what was done."
if [ "$report_due" = yes ] && [ -f "reports/$today.md" ]; then
  save_work "$msg: $(python3 scripts/summarize.py --week)"
else
  save_work "Daily review $today: $(($backlog - $(python3 scripts/summarize.py --backlog))) papers reviewed, $(($todo - $(python3 scripts/summarize.py --todo-count))) genes rechecked"
fi
sync
git push --quiet
echo "Pushed. $(python3 scripts/summarize.py --todo-count) genes left to recheck."

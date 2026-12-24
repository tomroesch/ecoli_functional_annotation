#!/bin/bash
# Runs the Claude review (UPDATE_INSTRUCTIONS.md parts B, C and D) on this Mac and pushes
# the result to GitHub. Uses Claude Code logged in with your Claude account and your
# own git credentials: no API key and no GitHub app needed.
#
#   scripts/local_review.sh install     schedule it (macOS launchd) at 09:07, 13:07 and
#                                       18:07; it does the work once a day, so a later slot
#                                       catches up if an earlier one failed (e.g. no network
#                                       right after wake). A slot missed while the Mac
#                                       sleeps starts on wake.
#   scripts/local_review.sh uninstall   stop the daily runs
#   scripts/local_review.sh now         run once now (even if it already ran today)
#
# Each run: git pull; on Mondays review waiting papers, complete evidence for listed
# genes and write the weekly report; on other days review papers if more than 20 wait
# and complete evidence while genes are listed (summarize.py --todo); commit and push.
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
  echo "Installed: runs at 09:07, 13:07 and 18:07 (work done once a day). Log: $LOG"
  exit 0 ;;
uninstall)
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Uninstalled."
  exit 0 ;;
esac

cd "$REPO"
DONE="$REPO/.git/local_review_done"   # date of the last successful run (not tracked by git)
if [ "${1:-}" != "now" ] && [ "$(cat "$DONE" 2>/dev/null)" = "$(date +%F)" ]; then
  exit 0   # already done today
fi
echo "=== $(date '+%F %T') ==="
# Right after wake the network may not be up yet: wait up to 10 minutes for GitHub.
for i in $(seq 1 20); do
  git ls-remote --heads origin >/dev/null 2>&1 && break
  [ "$i" = 20 ] && { echo "GitHub not reachable for 10 minutes; will try again at the next slot."; exit 1; }
  sleep 30
done
git pull --rebase --quiet
backlog=$(python3 scripts/summarize.py --backlog)
todo=$(python3 scripts/summarize.py --todo-count)
today=$(date +%F)
parts=()
if [ "$(date +%u)" = 1 ] || [ "$backlog" -gt 20 ]; then parts+=("part B (review procedure, up to 150 papers)"); fi
if [ "$todo" -gt 0 ]; then parts+=("part D (recheck of classifications, up to 100 genes)"); fi
if [ "$(date +%u)" = 1 ]; then
  parts+=("part C (weekly report)"); msg="Weekly update $today"
else
  parts+=("do not write a report"); msg="Daily review $today"
fi
if [ ${#parts[@]} -le 1 ] && [ "$(date +%u)" != 1 ]; then
  echo "$backlog papers waiting, $todo genes need evidence work; nothing to do today."
  date +%F > "$DONE"
  exit 0
fi
task=$(IFS=';'; echo "${parts[*]}" | sed 's/;/, then /g')
echo "$backlog papers waiting, $todo genes need evidence work; running Claude: $task"
# Unattended run: the session ends when Claude's turn ends, so no background helper
# agents (their results would be lost); Claude must finish the whole task itself.
claude -p "Carry out UPDATE_INSTRUCTIONS.md in this repository: $task. Skip part A (the scans run on GitHub). Do all the work yourself in this session: do not start subagents or background tasks, and do not end your turn until every listed paper and gene in scope is done and summarize.py has run. Do not commit or push; this script does that." \
  --permission-mode acceptEdits \
  --disallowedTools "Task,Agent" \
  --allowedTools "Bash(python3:*),Bash(python:*),Bash(curl:*),Bash(git status:*),Bash(git diff:*),Read,Write,Edit,Glob,Grep,WebFetch" \
  --max-turns 800
python3 scripts/summarize.py
git add data docs reports
if git diff --cached --quiet; then echo "No changes."; date +%F > "$DONE"; exit 0; fi
if [ "$(date +%u)" = 1 ]; then
  git commit --quiet -m "$msg: $(python3 scripts/summarize.py --week)"
else
  git commit --quiet -m "$msg: $(($backlog - $(python3 scripts/summarize.py --backlog))) papers reviewed, $(($todo - $(python3 scripts/summarize.py --todo-count))) genes rechecked"
fi
git pull --rebase --quiet
git push --quiet
date +%F > "$DONE"
echo "Pushed."

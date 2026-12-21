#!/bin/bash
# Runs the Claude review (UPDATE_INSTRUCTIONS.md parts B and C) on this Mac and pushes
# the result to GitHub. Uses Claude Code logged in with your Claude account and your
# own git credentials: no API key and no GitHub app needed.
#
#   scripts/local_review.sh install     run it every day at 09:07 (macOS launchd);
#                                       a run missed while the Mac sleeps starts on wake
#   scripts/local_review.sh uninstall   stop the daily runs
#   scripts/local_review.sh             run once now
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
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>7</integer></dict>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATH</string></dict>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
EOF
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
  echo "Installed: runs daily at 09:07. Log: $LOG"
  exit 0 ;;
uninstall)
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Uninstalled."
  exit 0 ;;
esac

cd "$REPO"
echo "=== $(date '+%F %T') ==="
git pull --rebase --quiet
backlog=$(python3 scripts/summarize.py --backlog)
todo=$(python3 scripts/summarize.py --todo-count)
today=$(date +%F)
parts=()
if [ "$(date +%u)" = 1 ] || [ "$backlog" -gt 20 ]; then parts+=("part B (review procedure, up to 150 papers)"); fi
if [ "$todo" -gt 0 ]; then parts+=("part D (evidence completion, up to 50 genes)"); fi
if [ "$(date +%u)" = 1 ]; then
  parts+=("part C (weekly report)"); msg="Weekly update $today"
else
  parts+=("do not write a report"); msg="Daily review $today"
fi
if [ ${#parts[@]} -le 1 ] && [ "$(date +%u)" != 1 ]; then
  echo "$backlog papers waiting, $todo genes need evidence work; nothing to do today."
  exit 0
fi
task=$(IFS=';'; echo "${parts[*]}" | sed 's/;/, then /g')
echo "$backlog papers waiting, $todo genes need evidence work; running Claude: $task"
claude -p "Carry out UPDATE_INSTRUCTIONS.md in this repository: $task. Skip part A (the scans run on GitHub). Do not commit or push; this script does that." \
  --permission-mode acceptEdits \
  --allowedTools "Bash(python3:*),Bash(python:*),Bash(curl:*),Bash(git status:*),Bash(git diff:*),Read,Write,Edit,Glob,Grep,WebFetch" \
  --max-turns 400
python3 scripts/summarize.py
git add data docs reports
if git diff --cached --quiet; then echo "No changes."; exit 0; fi
if [ "$(date +%u)" = 1 ]; then
  git commit --quiet -m "$msg: $(python3 scripts/summarize.py --week)"
else
  git commit --quiet -m "$msg: $(($backlog - $(python3 scripts/summarize.py --backlog))) papers reviewed, $(($todo - $(python3 scripts/summarize.py --todo-count))) genes' evidence completed"
fi
git pull --rebase --quiet
git push --quiet
echo "Pushed."

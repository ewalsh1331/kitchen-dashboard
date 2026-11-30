#!/usr/bin/env bash
# Sunday weekly report: build last week's page and send the ntfy push (timer weekly-report.timer).
set -u
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$APP_DIR/data/weekly_report.log"
mkdir -p "$APP_DIR/data"
cd "$APP_DIR" || exit 1
echo "=== $(date '+%Y-%m-%d %H:%M:%S')" >> "$LOG"
if ! "$APP_DIR/.venv/bin/python" tools/weekly_report.py build --notify >> "$LOG" 2>&1; then
  topic="$("$APP_DIR/.venv/bin/python" -c 'import json,sys; print(json.load(open(sys.argv[1]))["ntfy_topic"])' "$APP_DIR/config.json")"
  curl -s -H "Title: Weekly report failed" -H "Tags: warning" \
    -d "Ask Claude to check data/weekly_report.log." "https://ntfy.sh/$topic" > /dev/null
  exit 1
fi

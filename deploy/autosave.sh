#!/usr/bin/env bash
# Nightly backup: commit any uncommitted changes and push to GitHub.
# Secrets are excluded by .gitignore. Installed by deploy/install-autosave.sh.
set -uo pipefail
cd "$(dirname "$0")/.."
LOG=data/autosave.log
mkdir -p data
GIT="git -c user.name=Eric -c user.email=e.walsh1331@gmail.com"

# Copy things that live outside the repo (or in git-ignored data/) into backup/, so they're
# saved too. backup/ is a copy: edit the originals, not these.
mirror() {  # $1 = source folder, $2 = name under backup/
  if [ -d "$1" ]; then
    rm -rf "backup/$2" && mkdir -p backup && cp -r "$1" "backup/$2"
  fi
}
mirror "$HOME/.claude/projects/-home-eric-kitchen-dashboard/memory" claude-memory
mirror data/launch_monitor launch_monitor
mkdir -p backup/claude-remote
cp "$HOME/start-claude.sh" "$HOME/.config/systemd/user/claude-remote.service" backup/claude-remote/ \
  || echo "$(date) couldn't copy the Remote Control startup files" >> "$LOG"

if [ -n "$(git status --porcelain)" ]; then
  git add -A
  $GIT commit -qm "Auto-save $(date '+%Y-%m-%d %H:%M')" && echo "$(date) committed changes" >> "$LOG"
fi

if git push -q origin HEAD 2>>"$LOG"; then
  echo "$(date) pushed $(git rev-parse --short HEAD)" >> "$LOG"
else
  echo "$(date) push FAILED (offline?) - will retry next run" >> "$LOG"
  exit 1
fi

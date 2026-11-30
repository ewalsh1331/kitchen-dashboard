#!/usr/bin/env bash
# Schedule the weekly report for Sundays 8:15 AM (after the 8:00 fitness sync adds Saturday's data),
# and make the dashboard reachable from Eric's own devices over Tailscale (tailnet only, not public):
#   https://kitchen-pi.<tailnet>.ts.net:8443/weekly
set -eu
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
U=~/.config/systemd/user
mkdir -p "$U"

cat > "$U/weekly-report.service" <<EOF
[Unit]
Description=Weekly fitness report
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/bash $APP_DIR/deploy/run_weekly_report.sh
EOF

cat > "$U/weekly-report.timer" <<EOF
[Unit]
Description=Weekly fitness report, Sundays 8:15 AM

[Timer]
OnCalendar=Sun *-*-* 08:15:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now weekly-report.timer
# Tailnet-only HTTPS proxy to the dashboard (port 443 stays the public connector Funnel).
tailscale serve --bg --https=8443 http://127.0.0.1:8080
systemctl --user list-timers weekly-report.timer --no-pager

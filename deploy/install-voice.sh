#!/usr/bin/env bash
# Install the voice assistant (voice/assistant.py) as a user service that starts at boot.
# It waits until a USB mic + speaker is plugged in, then listens for "Hey Jarvis".
#   Stop listening:   systemctl --user stop kitchen-voice
#   Turn off for good: systemctl --user disable --now kitchen-voice
set -eu
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p ~/.config/systemd/user

cat > ~/.config/systemd/user/kitchen-voice.service <<EOF
[Unit]
Description=Kitchen voice assistant ("Hey Jarvis")
After=network-online.target sound.target

[Service]
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/voice/.venv/bin/python $APP_DIR/voice/assistant.py run
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable kitchen-voice.service
systemctl --user restart kitchen-voice.service
systemctl --user --no-pager status kitchen-voice.service | head -n 5

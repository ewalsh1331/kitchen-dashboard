"""Print one line if the Pi's Claude login ends soon (or has ended); print nothing otherwise.

  .venv/bin/python tools/login_check.py              # warns at 5 days or less
  .venv/bin/python tools/login_check.py --within 60  # to test the message

Used by deploy/checkin.sh. The login (which lasts about a month) runs Remote Control, the 8 PM
check-in and the voice assistant, and can only be renewed by Eric signing in.
"""
import argparse
import datetime as dt
import json
import subprocess
from pathlib import Path
from zoneinfo import ZoneInfo

CLAUDE = Path.home() / ".local" / "bin" / "claude"


def main():
    p = argparse.ArgumentParser(description="Warn when the Pi's Claude login ends soon")
    p.add_argument("--within", type=int, default=5, help="warn at this many days or less (default 5)")
    a = p.parse_args()
    try:
        r = subprocess.run([str(CLAUDE), "auth", "status"], capture_output=True, text=True, timeout=60)
        s = json.loads(r.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return  # can't tell; the check-in's own failure alert covers a broken login
    if not s.get("loggedIn"):
        print("The Pi's Claude login has ended. Sign in on the Pi: ~/.local/bin/claude auth login")
        return
    if not s.get("loginExpiresAt"):
        return
    ends = dt.datetime.fromisoformat(s["loginExpiresAt"].replace("Z", "+00:00"))
    left = ends - dt.datetime.now(dt.timezone.utc)
    if left <= dt.timedelta(days=a.within):
        when = ends.astimezone(ZoneInfo("America/Chicago")).strftime("%a %b %-d, %-I:%M %p")
        print(f"Pi Claude login ends {when}. Ask Kitchen Pi for a sign-in link before then.")


if __name__ == "__main__":
    main()

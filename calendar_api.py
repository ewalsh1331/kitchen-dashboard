"""Phone calendar: month / week / day views of Claude Calendar, plus what was done on past days.

Hooked in from app.py with:  import calendar_api; calendar_api.register(app, _credentials)
GET /calendar                  -> static/calendar.html (phone page, read-only)
GET /api/calendar?offset=N     -> month N months from now (-12..12): Sunday-first week grid, events with
                                  start/end/location/kind, and "done" items (workout log program days,
                                  Garmin activities, real golf rounds) for past days.
"""
import datetime as dt
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import jsonify, request, send_from_directory
from googleapiclient.discovery import build

import health_api
import month_api

BASE = Path(__file__).resolve().parent
KINDS = {"3": "block", "2": "appt", "8": "task", "7": "block", "5": "appt"}
EVENT_TTL, DONE_TTL = 120, 600

_lock = threading.Lock()
_events: dict = {}
_done = {"at": 0.0, "data": {}}


def _fetch(offset, creds_fn):
    cfg = month_api._config()
    tz = ZoneInfo(cfg["timezone"])
    today = dt.datetime.now(tz).date()
    first, last = month_api._month_bounds(today, offset)
    weeks = month_api._grid(first, last)
    t_min = dt.datetime.combine(dt.date.fromisoformat(weeks[0][0]), dt.time.min, tz).isoformat()
    t_max = dt.datetime.combine(dt.date.fromisoformat(weeks[-1][-1]) + dt.timedelta(days=1), dt.time.min, tz).isoformat()
    service = build("calendar", "v3", credentials=creds_fn(), cache_discovery=False)
    items, token = [], None
    while True:
        resp = service.events().list(calendarId=cfg["calendar_id"], timeMin=t_min, timeMax=t_max, singleEvents=True,
                                     orderBy="startTime", maxResults=250, pageToken=token).execute()
        items += resp.get("items", [])
        token = resp.get("nextPageToken")
        if not token:
            break
    by_day = {}
    for ev in items:
        s, e = ev["start"], ev["end"]
        entry = {"title": ev.get("summary", "(no title)"), "kind": KINDS.get(ev.get("colorId", ""), "other"),
                 "location": ev.get("location", "")}
        if "date" in s:                                  # all-day, maybe multi-day (end exclusive)
            d, end = dt.date.fromisoformat(s["date"]), dt.date.fromisoformat(e["date"])
            entry["all_day"] = True
            while d < end:
                by_day.setdefault(d.isoformat(), []).append(entry)
                d += dt.timedelta(days=1)
        else:
            start = dt.datetime.fromisoformat(s["dateTime"]).astimezone(tz)
            end = dt.datetime.fromisoformat(e["dateTime"]).astimezone(tz)
            entry.update(all_day=False, start=start.strftime("%H:%M"), end=end.strftime("%H:%M"))
            by_day.setdefault(start.date().isoformat(), []).append(entry)
    return {"ok": True, "month": first.strftime("%B %Y"), "month_index": first.month, "offset": offset,
            "today": today.isoformat(), "weeks": weeks, "events": by_day}


def _fetch_done(creds_fn):
    """{date: [labels]} of what actually happened: program days, Garmin activities, golf rounds."""
    tz = health_api.TZ
    out = {}
    for d, names in health_api.workout_sessions().items():
        out.setdefault(d, []).extend(names)
    svc = build("sheets", "v4", credentials=creds_fn(), cache_discovery=False)
    for a in health_api.tab(svc, "Activities"):
        d, t = a.get("Date", "")[:10], a.get("Activity Type", "")
        mins = round((health_api.num(a.get("Duration (sec)")) or 0) / 60)
        if not d or t in ("strength_training", "golf"):
            if t == "strength_training" and d and d not in out:
                out.setdefault(d, []).append("Lift")
            continue
        if "running" in t:
            label = f"Run {(health_api.num(a.get('Distance (m)')) or 0) / 1609.34:.1f} mi"
        elif "tennis" in t:
            label = f"Tennis {mins}m"
        elif "cardio" in t:
            label = f"Cardio {mins}m"
        else:
            label = f"{a.get('Activity Name') or t.replace('_', ' ').title()} {mins}m"
        out.setdefault(d, []).append(label)
    for r in health_api.tab(svc, "Golf Rounds"):
        if r.get("Starttime") and (health_api.num(r.get("Holescompleted")) or 0) >= 9 and health_api.num(r.get("Strokes")):
            d = dt.datetime.fromisoformat(r["Starttime"].replace("Z", "+00:00")).astimezone(tz).date().isoformat()
            out.setdefault(d, []).append(f"Golf {int(health_api.num(r['Strokes']))} · {r.get('Coursename', '')}")
    return out


def register(app, creds_fn):
    static = str(BASE / "static")

    @app.route("/calendar")
    def calendar_page():
        return send_from_directory(static, "calendar.html", max_age=0)

    @app.route("/api/calendar")
    def api_calendar():
        try:
            offset = max(-12, min(12, int(request.args.get("offset", 0))))
        except ValueError:
            offset = 0
        with _lock:
            hit = _events.get(offset)
            if not hit or time.time() - hit[0] > EVENT_TTL:
                try:
                    _events[offset] = (time.time(), _fetch(offset, creds_fn))
                except Exception as exc:
                    return jsonify({"ok": False, "error": str(exc)})
            data = dict(_events[offset][1])
            if time.time() - _done["at"] > DONE_TTL:
                try:
                    _done.update(at=time.time(), data=_fetch_done(creds_fn))
                except Exception:
                    pass                                   # keep the last "done" data
            days = {d for w in data["weeks"] for d in w}
            data["done"] = {d: v for d, v in _done["data"].items() if d in days and d < data["today"]}
            return jsonify(data)

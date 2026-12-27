"""Live, read-only look at one day's Oura + Garmin data (default: today). Prints JSON.

Run it through the tool, which any allowed session can use:
  .venv/bin/python tools/fitness.py today [--date YYYY-MM-DD] [--fresh]

Never writes to the Google Sheet, on purpose. The daily sync only adds a day's
activities when that day is missing from the sheet, so saving a partial row for
today would lose anything done later, and the Health screen would treat today
as a finished day.

Results are cached for 10 minutes (Garmin has rate-limited this account before).
"""
import argparse
import contextlib
import datetime as dt
import json
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
CACHE = HERE.parent / "data" / "cache" / "today.json"
CACHE_SECONDS = 600


def oura(day):
    import oura_to_sheets as o
    s = o.oura_session()
    d = o.get_oura_data(s, day)
    keep = ["steps", "activity_score", "calories_active", "calories_total", "sleep_score", "sleep_total_seconds",
            "sleep_avg_hrv_ms", "sleep_lowest_heart_rate", "readiness_score"]
    out = {k: d.get(k) for k in keep}
    out["workouts"] = [{k: w.get(k) for k in ("activity", "intensity", "start_datetime", "end_datetime", "calories", "source")}
                       for w in o.get_workouts_for_date(s, day)]
    return out


def garmin(day):
    import garmin_to_sheets as g
    client = g.garmin_login()
    st = client.get_stats(day) or {}
    out = {
        "steps": st.get("totalSteps"),
        "intensity_minutes_moderate": st.get("moderateIntensityMinutes"),
        "intensity_minutes_vigorous": st.get("vigorousIntensityMinutes"),
        "resting_hr": st.get("restingHeartRate"),
        "body_battery_now": st.get("bodyBatteryMostRecentValue"),
    }
    out["activities"] = [
        {"name": a["activity_name"], "type": a["activity_type"], "start_local": a["start_time_local"],
         "minutes": round((a["duration_seconds"] or 0) / 60), "distance_m": round(a["distance_meters"] or 0),
         "calories": a["calories"], "avg_hr": a["avg_hr"]}
        for a in g.get_activities_for_date(client, day)]
    return out


def main():
    p = argparse.ArgumentParser(description="Live Oura + Garmin data for one day (read-only)")
    p.add_argument("--date", help="YYYY-MM-DD (default: today in Chicago)")
    p.add_argument("--fresh", action="store_true", help="skip the 10-minute cache")
    a = p.parse_args()
    day = dt.date.fromisoformat(a.date).isoformat() if a.date else dt.datetime.now(ZoneInfo("America/Chicago")).date().isoformat()

    if not a.fresh and CACHE.exists():
        old = json.loads(CACHE.read_text())
        if old.get("date") == day and time.time() - old.get("fetched_ts", 0) < CACHE_SECONDS:
            print(json.dumps(old, indent=2, ensure_ascii=False))
            return

    out = {"date": day, "fetched_at": dt.datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d %H:%M %Z"),
           "fetched_ts": int(time.time()),
           "note": "Live and partial. Only as current as the last time each device synced to its phone app."}
    # The sync modules print warnings to stdout; keep stdout clean for the JSON.
    with contextlib.redirect_stdout(sys.stderr):
        for name, fn in (("oura", oura), ("garmin", garmin)):
            try:
                out[name] = fn(day)
            except Exception as e:  # one source failing shouldn't hide the other
                out[name] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    if not any("error" in out[k] for k in ("oura", "garmin")):
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(out))
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

"""Weekly report: training, activity, sleep & recovery, goals, trends, strength progress, focus.

Built by the Pi every Sunday morning (deploy/run_weekly_report.sh, timer weekly-report.timer) for the
Sun-Sat week that just ended, saved as data/weekly/YYYY-MM-DD.html (the week's Saturday) and served at
/weekly by the dashboard (weekly_api.py). --notify sends the ntfy push with the headline.

  .venv/bin/python tools/weekly_report.py build                 # last full week (ending last Saturday)
  .venv/bin/python tools/weekly_report.py build --end 2026-11-28
  .venv/bin/python tools/weekly_report.py build --notify

Sources (read-only): Fitness Data sheet (Oura, Garmin, Activities, Golf Rounds, Golf Holes), the workout
log (cached OneDrive copy in data/cache/), the Weekly Review pending list. Oura and Garmin are always
labeled and never blended. Goals live in config.json -> weekly_goals.
"""
import argparse
import datetime as dt
import html
import json
import shutil
import statistics as st
import subprocess
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from googleapiclient.discovery import build

from google_auth import CONFIG, credentials

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
from health_api import with_oura_workouts  # noqa: E402  (shared with the Health screen)

TZ = ZoneInfo(CONFIG["timezone"])
SHEET_ID = CONFIG.get("fitness_sheet_id")
OUT_DIR = BASE / "data" / "weekly"
LOG_REMOTE = CONFIG.get("workout_log_remote", "onedrive:Fitness_Program_Log.xlsx")
LOG_CACHE = BASE / "data" / "cache" / "Fitness_Program_Log.xlsx"
PUBLIC_URL = CONFIG.get("weekly_report_url", "")
GOALS = {"lifts": 3, "intensity_minutes": 150, "steps": 10000, "sleep_hours": 7.5, "weigh_ins": 3,
         **CONFIG.get("weekly_goals", {})}
PROGRAM = ["Pull #1", "Push #1", "Legs #1", "Arms & Weak Points #1",
           "Pull #2", "Push #2", "Legs #2", "Arms & Weak Points #2"]
LB = 453.592


# ---------------------------------------------------------------- helpers

def num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def nz(v):
    x = num(v)
    return x if x else None


def day_steps(o_row, g_row):
    """Oura steps (Eric's preference), unless Garmin is 1.5x+ higher: the ring was off or charging."""
    o, g = nz((o_row or {}).get("Steps")), nz((g_row or {}).get("Steps"))
    return g if g and (o is None or g > 1.5 * o) else o


def mean(vals):
    v = [x for x in vals if x is not None]
    return st.mean(v) if v else None


def esc(s):
    return html.escape(str(s))


def hm(hours):
    if hours is None:
        return "—"
    m = round(hours * 60)
    return f"{m // 60}h {m % 60:02d}m"


def fmt_int(x):
    return "—" if x is None else f"{round(x):,}"


def day_label(d, fmt="%a %-d"):
    return dt.date.fromisoformat(d).strftime(fmt)


def week_days(end):
    return [(end - dt.timedelta(days=i)).isoformat() for i in range(6, -1, -1)]


def tab(svc, name):
    values = svc.spreadsheets().values().get(spreadsheetId=SHEET_ID, range=f"'{name}'").execute().get("values", [])
    if not values:
        return []
    head = values[0]
    return [dict(zip(head, r + [""] * (len(head) - len(r)))) for r in values[1:] if any(c.strip() for c in r)]


def by_date(rows):
    return {r["Date"][:10]: r for r in rows if r.get("Date")}


def short_day(name):
    return str(name).split(" (")[0].strip().replace("Arms & Weak Points", "Arms")


def program_index(name):
    base = str(name).split(" (")[0].strip()
    return PROGRAM.index(base) if base in PROGRAM else None


# ---------------------------------------------------------------- data

def load_workout_log():
    """Workout Log rows from the cached OneDrive copy (refreshed here so the report is current)."""
    try:
        LOG_CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = LOG_CACHE.with_suffix(".tmp")
        subprocess.run([shutil.which("rclone") or "/usr/bin/rclone", "copyto", LOG_REMOTE, str(tmp)],
                       check=True, capture_output=True, timeout=90)
        tmp.replace(LOG_CACHE)
    except Exception:
        pass  # fall back to the last cached copy
    if not LOG_CACHE.exists():
        return []
    from openpyxl import load_workbook
    ws = load_workbook(LOG_CACHE, read_only=True, data_only=True)["Workout Log"]
    rows = ws.iter_rows(values_only=True)
    head = [str(h) if h else "" for h in next(rows)]
    out = []
    for r in rows:
        rec = dict(zip(head, r))
        if isinstance(rec.get("Date"), dt.datetime) and rec.get("Exercise"):
            rec["date"] = rec["Date"].date().isoformat()
            out.append(rec)
    return out


def pending_items():
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from gcal import _review, _split
        _, items = _split(_review().get("description", ""))
        return [i.lstrip("-•* ").strip() for i in items]
    except Exception:
        return []


def best_set(rec):
    """(weight, reps) of the heaviest numeric set; None if no numeric weights."""
    best = None
    for n in range(1, 5):
        w, r = num(rec.get(f"Set {n} Weight")), num(rec.get(f"Set {n} Reps"))
        if w is None or r is None:
            continue
        if best is None or (w, r) > best:
            best = (w, r)
    return best


# ---------------------------------------------------------------- analysis

def week_stats(days, oura, garmin, acts, log):
    o = [oura.get(d, {}) for d in days]
    g = [garmin.get(d, {}) for d in days]
    steps = [day_steps(a, b) for a, b in zip(o, g)]
    sleep_h = [num(r.get("Sleep Total (sec)")) / 3600 if (num(r.get("Sleep Total (sec)")) or 0) >= 3600 else None for r in o]
    weights = [num(r.get("Weight (g)")) / LB if nz(r.get("Weight (g)")) else None for r in g]
    wk_acts = [a for a in acts if a.get("Date", "")[:10] in days]
    lift_days = sorted({r["date"] for r in log if r["date"] in days})
    by_type = {}
    for a in wk_acts:
        t = a.get("Activity Type", "")
        key = ("Strength" if t == "strength_training" else "Tennis" if "tennis" in t else "Running" if "running" in t
               else "Golf" if t == "golf" else "Cardio" if "cardio" in t else a.get("Activity Name") or t.replace("_", " ").title())
        e = by_type.setdefault(key, {"n": 0, "min": 0.0, "cal": 0.0, "dist": 0.0})
        e["n"] += 1
        e["min"] += (num(a.get("Duration (sec)")) or 0) / 60
        e["cal"] += num(a.get("Calories")) or 0
        e["dist"] += (num(a.get("Distance (m)")) or 0) if key == "Running" else 0
    vo2 = [nz(r.get("VO2 Max (Running)")) for r in g]
    return {
        "steps": mean(steps),
        "steps_g": mean([nz(r.get("Steps")) for r in g]),
        "steps_total": sum(x or 0 for x in steps),
        "low_step_days": [d for d, x in zip(days, steps) if x is not None and x < 8000],
        "active_cal": mean([nz(r.get("Calories Active")) for r in o]),
        "total_cal": mean([nz(r.get("Calories Total")) for r in o]),
        "total_cal_g": mean([nz(r.get("Calories Total")) for r in g]),
        "sleep_h": mean(sleep_h),
        "sleep_nights": [(d, h, nz(r.get("Sleep Score"))) for d, h, r in zip(days, sleep_h, o) if h],
        "sleep_score": mean([nz(r.get("Sleep Score")) for r in o]),
        "hrv_o": mean([nz(r.get("Sleep Avg HRV (ms)")) for r in o]),
        "hrv_g": mean([nz(r.get("HRV Overnight Avg (ms)")) for r in g]),
        "readiness": mean([nz(r.get("Readiness Score")) for r in o]),
        "rhr_g": mean([nz(r.get("Resting HR")) for r in g]),
        "mod": sum(num(r.get("Intensity Minutes (Moderate)")) or 0 for r in g),
        "vig": sum(num(r.get("Intensity Minutes (Vigorous)")) or 0 for r in g),
        "weights": [w for w in weights if w],
        "weigh_ins": sum(1 for w in weights if w),
        "lift_days": lift_days,
        "lifts": len(lift_days),
        "types": by_type,
        "sessions": len(wk_acts) + sum(1 for d in lift_days if not any(
            a.get("Date", "")[:10] == d and a.get("Activity Type") == "strength_training" for a in wk_acts)),
        "train_min": sum(e["min"] for e in by_type.values()),
        "train_cal": sum(e["cal"] for e in by_type.values()),
        "vo2": next((v for v in reversed(vo2) if v), None),
    }


def goal_results(s, ever_weighed):
    g = GOALS
    return [
        ("lifts", f"Lift {g['lifts']}+ times", s["lifts"] >= g["lifts"], None,
         f"{s['lifts']} of {g['lifts']}"),
        ("intensity", f"{g['intensity_minutes']}+ intensity min", s["mod"] + s["vig"] >= g["intensity_minutes"], "GARMIN",
         f"{round(s['mod'] + s['vig'])} · moderate {round(s['mod'])} + vigorous {round(s['vig'])}"),
        ("steps", f"{g['steps']:,} steps / day", (s["steps"] or 0) >= g["steps"], "OURA",
         f"{fmt_int(s['steps'])} avg · {round(100 * (s['steps'] or 0) / g['steps'])}% of goal"),
        ("sleep", f"{hm(g['sleep_hours'])} sleep / night", (s["sleep_h"] or 0) >= g["sleep_hours"], "OURA",
         f"{hm(s['sleep_h'])} avg · {sum(1 for _, h, _ in s['sleep_nights'] if h >= g['sleep_hours'])} of {len(s['sleep_nights'])} nights made it"),
        ("weigh", f"{g['weigh_ins']}+ weigh-ins", s["weigh_ins"] >= g["weigh_ins"] if ever_weighed else None, "GARMIN",
         (f"{s['weigh_ins']} this week" + (f" · avg {mean(s['weights']):.1f} lb" if s["weights"] else ""))
         if ever_weighed else "Starts once you log weight in Garmin Connect"),
    ]


def strength_progress(log, days):
    """New bests this week (numeric weights, skipping 'not comparable' gym machines) and stalled lifts."""
    week, before = set(days), days[0]
    end = dt.date.fromisoformat(days[-1])
    sessions = {}
    for r in log:
        if "not comparable" in str(r.get("Notes") or "").lower():
            continue
        b = best_set(r)
        if b:
            sessions.setdefault(r["Exercise"], []).append((r["date"], b))
    bests, stalled = [], []
    for ex, ss in sessions.items():
        ss.sort()
        now = [b for d, b in ss if d in week]
        prev = [b for d, b in ss if d < before]
        if now:
            cur = max(now)
            if not prev:
                bests.append((ex, cur, None, 0.0))
            elif cur > max(prev):
                p = max(prev)
                gain = (cur[0] - p[0]) / p[0] if cur[0] != p[0] else (cur[1] - p[1]) / max(p[1], 1) / 10
                bests.append((ex, cur, p, gain))
        upto = [(d, b) for d, b in ss if d <= days[-1]]
        if len(upto) >= 3:
            top = max(b[0] for _, b in upto)
            first_top = min(d for d, b in upto if b[0] == top)
            last = upto[-1][0]
            if (end - dt.date.fromisoformat(first_top)).days >= 56 and (end - dt.date.fromisoformat(last)).days <= 21:
                best_at_top = max(b for _, b in upto if b[0] == top)
                stalled.append((ex, best_at_top, first_top))
    bests.sort(key=lambda x: (x[2] is None, -x[3]))
    return bests[:6], stalled[:2]


def next_program_day(log):
    seen = []
    for r in sorted(log, key=lambda r: r["date"]):
        i = program_index(r.get("Day"))
        if i is not None and (not seen or seen[-1][0] != r["date"]):
            seen.append((r["date"], i))
    if not seen:
        return PROGRAM[0]
    cursor = seen[0][1]
    for _, i in seen[1:]:
        if (i - cursor) % 8 <= 4:     # forward step; a step backwards is a swapped day, not a restart
            cursor = i
    return PROGRAM[(cursor + 1) % 8]


def golf_rounds(rounds, holes, days):
    out = []
    for r in rounds:
        if not r.get("Starttime") or (num(r.get("Holescompleted")) or 0) < 9 or not num(r.get("Strokes")):
            continue
        d = dt.datetime.fromisoformat(r["Starttime"].replace("Z", "+00:00")).astimezone(TZ).date().isoformat()
        n = int(num(r["Holescompleted"]))
        par = sum(int(c) for c in (r.get("Holepars") or "")[:n] if c.isdigit())
        hs = [h for h in holes if h.get("Scorecard Id") == r.get("Id") and num(h.get("Strokes")) and num(h.get("Par"))]
        putts = sum(num(h.get("Putts")) or 0 for h in hs)
        gir = sum(1 for h in hs if num(h["Strokes"]) - (num(h.get("Putts")) or 0) <= num(h["Par"]) - 2) if putts else None
        strokes = int(num(r["Strokes"]))
        out.append({"date": d, "course": r.get("Coursename", ""), "holes": n, "strokes": strokes,
                    "to_par": strokes - par if par else None, "putts": int(putts) if putts else None,
                    "gir": f"{gir}/{len(hs)}" if gir is not None else None})
    out.sort(key=lambda x: x["date"])
    return [x for x in out if x["date"] in days], (out[-1] if out else None)


# ---------------------------------------------------------------- render

def delta(cur, prev, unit="", good_up=True, fmt="{:+.0f}", same=0.5):
    if cur is None or prev is None:
        return '<span class="flat">—</span>'
    d = cur - prev
    if abs(d) < same:
        return '<span class="flat">same</span>'
    good = (d > 0) == good_up
    arrow = "▲" if d > 0 else "▼"
    return f'<span class="{"up" if good else "down"}">{arrow} {fmt.format(abs(d)).lstrip("+")}{unit}</span>'


def spark(vals, good_up=True, label="", value=""):
    pts = [v for v in vals if v is not None]
    if len(pts) < 2:
        return ""
    lo, hi = min(pts), max(pts)
    xs = [4 + i * 108 / (len(vals) - 1) for i in range(len(vals))]
    coords = [(x, 24 - ((v - lo) / (hi - lo) * 20 if hi > lo else 10)) for x, v in zip(xs, vals) if v is not None]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    first, last = pts[0], pts[-1]
    trend = "flat" if abs(last - first) < 0.03 * max(abs(first), 1) else ("up" if (last > first) == good_up else "down")
    arrow = {"flat": "≈", "up": "▲" if last > first else "▼", "down": "▲" if last > first else "▼"}[trend]
    cx, cy = coords[-1]
    return (f'<div class="tr"><span class="tl">{label}</span><svg viewBox="0 0 116 28"><polyline points="{poly}"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3"/></svg><span class="tv">{value}</span>'
            f'<span class="td {trend}">{arrow}</span></div>')


def focus_items(s, goals, stalled, next_day):
    items = []
    res = {k: ok for k, _, ok, _, _ in goals}
    if res["lifts"] is False:
        items.append(f"<b>Lifting:</b> {s['lifts']} of {GOALS['lifts']} sessions. Next up in the program: {esc(next_day)}.")
    if res["steps"] is False:
        low = ", ".join(day_label(d, "%a") for d in s["low_step_days"]) or "most days"
        items.append(f"<b>Steps:</b> {len(s['low_step_days'])} days under 8k ({low}). "
                     f"A 15–20 min walk on those days closes most of the gap to {GOALS['steps']:,}.")
    if res["sleep"] is False and s["sleep_h"]:
        gap = max(5, round((GOALS["sleep_hours"] - s["sleep_h"]) * 60 / 5) * 5)
        made = sum(1 for _, h, _ in s["sleep_nights"] if h >= GOALS["sleep_hours"])
        items.append(f"<b>Sleep:</b> {made} of {len(s['sleep_nights'])} nights reached {hm(GOALS['sleep_hours'])}. "
                     f"Lights out about {gap} min earlier would hit it on most nights.")
    if res["intensity"] is False:
        items.append(f"<b>Intensity:</b> {round(s['mod'] + s['vig'])} of {GOALS['intensity_minutes']} min. "
                     "One extra run, tennis session or cardio block gets you there.")
    if res["weigh"] is False:
        items.append(f"<b>Weigh-ins:</b> {s['weigh_ins']} this week. Aim for {GOALS['weigh_ins']} mornings so the trend is reliable.")
    for ex, (w, r), since in stalled:
        step = 10 if w >= 100 else 5
        items.append(f"<b>{esc(ex)}:</b> stuck at {w:g} × {r:g} since {day_label(since, '%b %-d')}. "
                     f"Next time, aim for {w + step:g} × {max(1, int(r) - 2) if r > 10 else int(r)}.")
    if not items:
        items.append("<b>All goals hit.</b> Keep the same rhythm next week.")
    return items[:3]


def render(end, s, p, trend_weeks, goals, streaks, bests, stalled, next_day, golf_wk, golf_last, days, oura, garmin,
           acts, log, pending, archive):
    title = f"Week of {dt.date.fromisoformat(days[0]).strftime('%b %-d')} – {dt.date.fromisoformat(days[-1]).strftime('%-d')}" \
        if days[0][:7] == days[-1][:7] else \
        f"Week of {dt.date.fromisoformat(days[0]).strftime('%b %-d')} – {dt.date.fromisoformat(days[-1]).strftime('%b %-d')}"
    prev_label = f"{dt.date.fromisoformat(days[0]) - dt.timedelta(days=7):%b %-d} – {dt.date.fromisoformat(days[-1]) - dt.timedelta(days=7):%b %-d}"

    head = f"""
  <div class="headline">
    <div class="stat"><div class="v">{s['sessions']}</div><div class="l">Sessions</div><div class="d">{delta(s['sessions'], p['sessions'], same=1, fmt='{:+.0f}')}</div></div>
    <div class="stat"><div class="v">{hm(s['train_min'] / 60)}</div><div class="l">Training</div><div class="d">{delta(s['train_min'], p['train_min'], ' min', same=10)}</div></div>
    <div class="stat"><div class="v">{fmt_int(s['hrv_o'])}<small> ms</small></div><div class="l">HRV · Oura</div><div class="d">{delta(s['hrv_o'], p['hrv_o'], ' ms', same=2)}</div></div>
    <div class="stat"><div class="v">{hm(s['sleep_h'])}</div><div class="l">Sleep · Oura</div><div class="d">{delta(s['sleep_h'] and s['sleep_h'] * 60, p['sleep_h'] and p['sleep_h'] * 60, ' min', same=5)}</div></div>
  </div>"""

    grows = []
    for (key, label, ok, src, detail) in goals:
        cls, icon = ("off", "–") if ok is None else ("ok", "✓") if ok else ("miss", "✕")
        st_ = streaks.get(key, "")
        grows.append(f'<div class="goal {cls}"><div class="gi">{icon}</div><div class="gt"><b>{esc(label)}</b>'
                     f'{f" <span class=src>{src}</span>" if src else ""}<span>{esc(detail)}</span></div><div class="gs">{esc(st_)}</div></div>')
    focus = focus_items(s, goals, stalled, next_day)

    tw = trend_weeks
    w_avgs = [mean(w["weights"]) for w in tw]
    trends = "".join([
        spark([w["hrv_o"] for w in tw], True, 'HRV <span class="src">OURA</span>',
              f"{fmt_int(tw[0]['hrv_o'])} → <b>{fmt_int(tw[-1]['hrv_o'])}</b> ms"),
        spark([w["readiness"] for w in tw], True, 'Readiness <span class="src">OURA</span>',
              f"{fmt_int(tw[0]['readiness'])} → <b>{fmt_int(tw[-1]['readiness'])}</b>"),
        spark([w["rhr_g"] for w in tw], False, 'Resting HR <span class="src">GARMIN</span>',
              f"{fmt_int(tw[0]['rhr_g'])} → <b>{fmt_int(tw[-1]['rhr_g'])}</b> bpm"),
        spark([w["sleep_h"] for w in tw], True, 'Sleep <span class="src">OURA</span>',
              f"{hm(tw[0]['sleep_h'])} → <b>{hm(tw[-1]['sleep_h'])}</b>"),
        spark([w["mod"] + w["vig"] for w in tw], True, 'Intensity min <span class="src">GARMIN</span>',
              f"{fmt_int(tw[0]['mod'] + tw[0]['vig'])} → <b>{fmt_int(tw[-1]['mod'] + tw[-1]['vig'])}</b>"),
        spark([w["lifts"] for w in tw], True, "Lifts / week", " · ".join(str(w["lifts"]) for w in tw[:-1]) + f" · <b>{tw[-1]['lifts']}</b>"),
        spark([w["steps"] for w in tw], True, 'Steps <span class="src">OURA</span>',
              f"{fmt_int(tw[0]['steps'])} → <b>{fmt_int(tw[-1]['steps'])}</b>"),
        spark(w_avgs, False, 'Weight <span class="src">GARMIN</span>',
              f"<b>{w_avgs[-1]:.1f}</b> lb" if w_avgs[-1] else "") if sum(1 for x in w_avgs if x) >= 2 else "",
    ])
    week_ranges = ", ".join(f"{dt.date.fromisoformat(w['days'][0]):%b %-d}–{dt.date.fromisoformat(w['days'][-1]):%-d}" for w in tw)

    order = ["Strength", "Tennis", "Running", "Golf", "Cardio"]
    types = sorted(s["types"].items(), key=lambda kv: (order.index(kv[0]) if kv[0] in order else 9, kv[0]))
    top = max([e["min"] for _, e in types] or [1])
    colors = {"Strength": "var(--train)", "Tennis": "var(--appt)", "Running": "var(--sleep)", "Golf": "var(--golf)"}
    bars = "".join(f'<div class="bar" style="--c:{colors.get(k, "var(--muted)")}"><span>{esc(k)} ×{e["n"]}</span>'
                   f'<div class="track"><div class="fill" style="width:{max(4, e["min"] / top * 100):.0f}%"></div></div>'
                   f'<span class="t">{hm(e["min"] / 60)}</span></div>' for k, e in types) or '<div class="note">No Garmin activities this week.</div>'
    run_mi = s["types"].get("Running", {}).get("dist", 0) / 1609.34
    p_run = p["types"].get("Running", {}).get("dist", 0) / 1609.34
    lifted = " · ".join(f"<b>{esc(short_day(next(r['Day'] for r in log if r['date'] == d)))}</b> ({day_label(d, '%a')})" for d in s["lift_days"]) or "none"

    if bests:
        brows = "".join(f'<tr><td>{esc(ex)}</td><td class="n"><b>{c[0]:g}</b> × {c[1]:g}</td>'
                        f'<td class="n">{f"{pv[0]:g} × {pv[1]:g}" if pv else "first time"}</td></tr>' for ex, c, pv, _ in bests)
        best_tbl = f'<table><tr><th>New bests this week</th><th class="n">Now</th><th class="n">Before</th></tr>{brows}</table>'
    else:
        best_tbl = '<div class="note">No new bests this week.</div>'
    stall_tbl = ""
    if stalled:
        srows = "".join(f'<tr><td>{esc(ex)}</td><td class="n">{w:g} × {r:g}, {day_label(since, "%b %-d")}</td>'
                        f'<td class="n">{w + (10 if w >= 100 else 5):g} × {max(1, int(r) - 2) if r > 10 else int(r)}</td></tr>'
                        for ex, (w, r), since in stalled)
        stall_tbl = f'<table><tr><th>Stalled</th><th class="n">Since</th><th class="n">Try next</th></tr>{srows}</table>'

    nights = s["sleep_nights"]
    best_n = max(nights, key=lambda x: (x[2] or 0, x[1])) if nights else None
    short_n = min(nights, key=lambda x: x[1]) if nights else None
    sleep_note = (f"Best night: {day_label(best_n[0], '%a')} ({fmt_int(best_n[2])}, {hm(best_n[1])}). "
                  f"Shortest: {day_label(short_n[0], '%a')} ({hm(short_n[1])}).") if nights else ""

    cells = []
    for d in days:
        chips = []
        for r in log:
            if r["date"] == d:
                n = short_day(r["Day"])
                if ("c-train", n) not in chips:
                    chips.append(("c-train", n))
        for a in acts:
            if a.get("Date", "")[:10] != d:
                continue
            t = a.get("Activity Type", "")
            if t == "strength_training":
                if not any(c == "c-train" for c, _ in chips):
                    chips.append(("c-train", "Lift"))
            elif "running" in t:
                chips.append(("c-cardio", f"Run {(num(a.get('Distance (m)')) or 0) / 1609.34:.1f} mi"))
            elif "tennis" in t:
                chips.append(("c-tennis", f"Tennis {round((num(a.get('Duration (sec)')) or 0) / 60)}m"))
            elif t != "golf":
                chips.append(("c-cardio", f"Cardio {round((num(a.get('Duration (sec)')) or 0) / 60)}m"))
        for gr in golf_wk:
            if gr["date"] == d:
                chips.append(("c-golf", f"Golf {gr['strokes']}"))
        st_steps = day_steps(oura.get(d), garmin.get(d))
        sc = nz(oura.get(d, {}).get("Sleep Score"))
        chip_html = "".join(f'<div class="chip {c}">{esc(t)}</div>' for c, t in chips) or '<div class="rest">rest</div>'
        cells.append(f'<div class="day"><div class="dn">{day_label(d)}</div>{chip_html}<div class="meta">'
                     f'{f"{st_steps / 1000:.1f}k steps" if st_steps else "—"}<br>sleep {fmt_int(sc)}</div></div>')

    if golf_wk:
        golf_html = "".join(f'<div><b>{esc(g["course"])}</b> · {day_label(g["date"], "%a %b %-d")} · <b>{g["strokes"]}</b>'
                            f'{f" ({g["to_par"]:+d})" if g["to_par"] is not None else ""}'
                            f'{f" · {g["putts"]} putts" if g["putts"] else ""}{f" · {g["gir"]} GIR" if g["gir"] else ""}</div>' for g in golf_wk)
    else:
        golf_html = "<div>No rounds this week.</div>" + (
            f'<div class="note">Last round: {esc(golf_last["course"])}, {day_label(golf_last["date"], "%a %b %-d")} · '
            f'<b>{golf_last["strokes"]}{f" ({golf_last["to_par"]:+d})" if golf_last["to_par"] is not None else ""}</b>'
            f'{f" · {golf_last["putts"]} putts" if golf_last["putts"] else ""}{f" · {golf_last["gir"]} GIR" if golf_last["gir"] else ""}</div>'
            if golf_last else "")
    if s["weights"]:
        wd = delta(mean(s["weights"]), mean(p["weights"]) if p["weights"] else None, " lb", good_up=False, fmt="{:+.1f}", same=0.2)
        weight_html = (f'<div><b>{mean(s["weights"]):.1f} lb</b> average · {s["weigh_ins"]} weigh-in{"s" if s["weigh_ins"] != 1 else ""} '
                       f'· {wd}</div><div class="note">Range {min(s["weights"]):.1f}–{max(s["weights"]):.1f} lb (Garmin).</div>')
    else:
        weight_html = ('<div>No weigh-ins this week.</div><div class="note">Weigh in 3–4 mornings a week '
                       '(Garmin Connect) and a trend line shows up here.</div>')
    pend = "".join(f"<li>{esc(i)}</li>" for i in pending) or "<li>Nothing on the list.</li>"
    arch = " · ".join(f'<a href="/weekly/{d}">{dt.date.fromisoformat(d) - dt.timedelta(days=6):%b %-d}</a>' for d in archive[:8])

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Weekly Report · {esc(title)}</title>
<style>{CSS}</style></head>
<body><main>
  <header><h1>{esc(title)}</h1><div class="sub">Sun–Sat · compared with {prev_label} · Oura and Garmin labeled, never blended</div></header>
  {head}
  <section class="card" style="--c: var(--up)"><h2>Weekly goals</h2><div class="goals">{"".join(grows)}</div></section>
  <section class="card focus" style="--c: var(--down)"><h2>Focus for next week</h2>
    <ol class="clean">{"".join(f"<li>{i}</li>" for i in focus)}</ol>
    <div class="note">Picked automatically from missed goals and stalled lifts. General suggestions, not medical advice.</div></section>
  <section class="card" style="--c: var(--ready)"><h2>4-week trends</h2><div class="trends">{trends}</div>
    <div class="note">Weeks {week_ranges}.</div></section>
  <section class="card" style="--c: var(--train)"><h2>Training</h2>
    <div class="bars">{bars}</div>
    <table>
      <tr><th></th><th class="n">This week</th><th class="n">Last week</th></tr>
      <tr><td>Workout calories <span class="src">GARMIN</span></td><td class="n">{fmt_int(s['train_cal'])}</td><td class="n">{fmt_int(p['train_cal'])}</td></tr>
      <tr><td>Moderate min <span class="src">GARMIN</span></td><td class="n">{fmt_int(s['mod'])}</td><td class="n">{fmt_int(p['mod'])}</td></tr>
      <tr><td>Vigorous min <span class="src">GARMIN</span></td><td class="n">{fmt_int(s['vig'])}</td><td class="n">{fmt_int(p['vig'])}</td></tr>
      <tr><td>Running distance</td><td class="n">{f"{run_mi:.1f} mi" if run_mi else "—"}</td><td class="n">{f"{p_run:.1f} mi" if p_run else "—"}</td></tr>
      <tr><td>VO2 max (running) <span class="src">GARMIN</span></td><td class="n">{fmt_int(s['vo2'])}</td><td class="n">{fmt_int(p['vo2'])}</td></tr>
    </table>
    <div class="note">Lifts logged: {lifted}. Next in the program: <b>{esc(next_day)}</b>.</div></section>
  <section class="card" style="--c: var(--golf)"><h2>Strength progress</h2>{best_tbl}{stall_tbl}
    <div class="note">From the workout log. Weights marked "not comparable" (other gyms) are skipped.</div></section>
  <div class="two">
    <section class="card" style="--c: var(--sleep)"><h2>Sleep &amp; recovery</h2>
      <table>
        <tr><th></th><th class="n">Avg</th><th class="n">vs last</th></tr>
        <tr><td>Sleep <span class="src">OURA</span></td><td class="n">{hm(s['sleep_h'])}</td><td class="n">{delta(s['sleep_h'] and s['sleep_h'] * 60, p['sleep_h'] and p['sleep_h'] * 60, ' min', same=5)}</td></tr>
        <tr><td>Sleep score <span class="src">OURA</span></td><td class="n">{fmt_int(s['sleep_score'])}</td><td class="n">{delta(s['sleep_score'], p['sleep_score'])}</td></tr>
        <tr><td>HRV <span class="src">OURA</span></td><td class="n">{fmt_int(s['hrv_o'])} ms</td><td class="n">{delta(s['hrv_o'], p['hrv_o'])}</td></tr>
        <tr><td>HRV <span class="src">GARMIN</span></td><td class="n">{fmt_int(s['hrv_g'])} ms</td><td class="n">{delta(s['hrv_g'], p['hrv_g'])}</td></tr>
        <tr><td>Readiness <span class="src">OURA</span></td><td class="n">{fmt_int(s['readiness'])}</td><td class="n">{delta(s['readiness'], p['readiness'])}</td></tr>
        <tr><td>Resting HR <span class="src">GARMIN</span></td><td class="n">{fmt_int(s['rhr_g'])}</td><td class="n">{delta(s['rhr_g'], p['rhr_g'], good_up=False, fmt='{:+.1f}', same=0.3)}</td></tr>
      </table>
      <div class="note">{sleep_note}</div></section>
    <section class="card" style="--c: var(--appt)"><h2>Activity</h2>
      <table>
        <tr><th></th><th class="n">Daily avg</th><th class="n">vs last</th></tr>
        <tr><td>Steps <span class="src">OURA</span></td><td class="n">{fmt_int(s['steps'])}</td><td class="n">{delta(s['steps'], p['steps'], fmt='{:+,.0f}', same=50)}</td></tr>
        <tr><td>Steps <span class="src">GARMIN</span></td><td class="n">{fmt_int(s['steps_g'])}</td><td class="n">{delta(s['steps_g'], p['steps_g'], fmt='{:+,.0f}', same=50)}</td></tr>
        <tr><td>Active cal <span class="src">OURA</span></td><td class="n">{fmt_int(s['active_cal'])}</td><td class="n">{delta(s['active_cal'], p['active_cal'], same=10)}</td></tr>
        <tr><td>Total burned <span class="src">OURA</span></td><td class="n">{fmt_int(s['total_cal'])}</td><td class="n">{delta(s['total_cal'], p['total_cal'], same=25)}</td></tr>
        <tr><td>Total burned <span class="src">GARMIN</span></td><td class="n">{fmt_int(s['total_cal_g'])}</td><td class="n">{delta(s['total_cal_g'], p['total_cal_g'], same=25)}</td></tr>
      </table>
      <div class="note">Week total: {fmt_int(s['steps_total'])} steps (Oura; Garmin on days the ring was clearly off).</div></section>
  </div>
  <section class="card" style="--c: var(--ready)"><h2>Day by day</h2><div class="days">{"".join(cells)}</div>
    <div class="note">Steps from Oura (Garmin on days the ring was clearly off); sleep score from Oura.</div></section>
  <div class="two">
    <section class="card" style="--c: var(--golf)"><h2>Golf</h2>{golf_html}</section>
    <section class="card" style="--c: var(--muted)"><h2>Weight</h2>{weight_html}</section>
  </div>
  <section class="card" style="--c: var(--fg)"><h2>For the 8:30 Weekly Review</h2><ul class="clean">{pend}</ul></section>
  <footer class="note">Built {dt.datetime.now(TZ):%a %b %-d, %-I:%M %p} by the kitchen Pi.{f" Past weeks: {arch}" if arch else ""}</footer>
</main></body></html>"""


CSS = """
:root { --bg:#f4f3f0; --panel:#fff; --panel2:#f0eee9; --fg:#1b1c1f; --muted:#6c6a66; --faint:#a3a09a; --line:#e3e0da;
  --train:#8a3f72; --appt:#4f8a63; --sleep:#4a6fa8; --ready:#7a62b8; --golf:#a8822f; --up:#2f7d4f; --down:#b2453f; color-scheme:light; }
@media (prefers-color-scheme: dark) { :root { --bg:#0f1115; --panel:#181b22; --panel2:#1f232b; --fg:#f0f1f3; --muted:#9097a3;
  --faint:#5d6370; --line:#272b34; --train:#c993b8; --appt:#9cc7a9; --sleep:#8fb0e0; --ready:#b9a6ee; --golf:#e3c48a;
  --up:#7fd19c; --down:#f08a84; color-scheme:dark; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.45 "Inter", system-ui, -apple-system, "Segoe UI", sans-serif;
  padding:18px max(16px, env(safe-area-inset-right)) 36px max(16px, env(safe-area-inset-left)); }
main { max-width:720px; margin:0 auto; display:flex; flex-direction:column; gap:14px; }
a { color:var(--sleep); }
header h1 { font-size:26px; letter-spacing:-0.02em; margin:0; } header .sub { color:var(--muted); margin-top:2px; }
.headline { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:8px; }
.stat { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:10px; min-width:0; }
.stat .v { font-size:22px; font-weight:650; font-variant-numeric:tabular-nums; line-height:1.1; } .stat .v small { font-size:13px; }
.stat .l { font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:.06em; margin-top:3px; }
.stat .d { font-size:12px; margin-top:3px; }
.up { color:var(--up); } .down { color:var(--down); } .flat { color:var(--muted); }
section.card { background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:14px; display:flex; flex-direction:column; gap:10px; min-width:0; }
section h2 { margin:0; font-size:12px; letter-spacing:.12em; text-transform:uppercase; display:flex; align-items:center; gap:8px; }
section h2::before { content:""; width:10px; height:10px; border-radius:3px; background:var(--c, var(--fg)); }
.note { font-size:13px; color:var(--muted); }
table { width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; }
th { text-align:left; font-size:11px; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); font-weight:600; padding:4px 6px 6px 0; }
td { padding:7px 6px 7px 0; border-top:1px solid var(--line); vertical-align:top; }
td.n, th.n { text-align:right; white-space:nowrap; }
.src { font-size:10px; font-weight:700; letter-spacing:.05em; color:var(--muted); border:1px solid var(--line); border-radius:4px; padding:0 4px; margin-left:4px; vertical-align:1px; }
.bars { display:flex; flex-direction:column; gap:7px; }
.bar { display:grid; grid-template-columns:96px 1fr 60px; gap:8px; align-items:center; font-size:13px; white-space:nowrap; }
.bar .track { height:12px; background:var(--panel2); border-radius:6px; overflow:hidden; }
.bar .fill { height:100%; border-radius:6px; background:var(--c); } .bar .t { text-align:right; color:var(--muted); font-variant-numeric:tabular-nums; }
.days { display:grid; grid-template-columns:repeat(7, minmax(0,1fr)); gap:5px; }
.day { background:var(--panel2); border-radius:9px; padding:7px 4px; text-align:center; display:flex; flex-direction:column; gap:4px; min-width:0; }
.day .dn { font-size:12px; font-weight:650; }
.day .chip { font-size:10px; line-height:1.2; border-radius:5px; padding:2px; color:var(--bg); font-weight:650; overflow:hidden; text-overflow:ellipsis; background:var(--muted); }
.chip.c-train { background:var(--train); } .chip.c-tennis { background:var(--appt); } .chip.c-golf { background:var(--golf); }
.day .rest { font-size:11px; color:var(--faint); } .day .meta { font-size:10px; color:var(--muted); margin-top:auto; line-height:1.3; }
ul.clean, ol.clean { margin:0; padding-left:18px; display:flex; flex-direction:column; gap:6px; }
.two { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
.goals { display:flex; flex-direction:column; gap:6px; }
.goal { display:grid; grid-template-columns:28px 1fr auto; gap:10px; align-items:center; padding:8px 10px; border-radius:10px; background:var(--panel2); }
.goal .gi { width:26px; height:26px; border-radius:50%; display:grid; place-items:center; font-weight:800; font-size:14px; color:var(--bg); }
.goal.ok .gi { background:var(--up); } .goal.miss .gi { background:var(--down); } .goal.off .gi { background:var(--faint); } .goal.off { opacity:.7; }
.goal .gt { min-width:0; } .goal .gt span:not(.src) { display:block; font-size:12px; color:var(--muted); }
.goal .gs { font-size:12px; color:var(--muted); white-space:nowrap; text-align:right; }
.trends { display:flex; flex-direction:column; }
.tr { display:grid; grid-template-columns:minmax(0,1.2fr) 96px minmax(0,1fr) 28px; gap:8px; align-items:center; font-size:13px; padding:5px 0; border-top:1px solid var(--line); }
.tr:first-child { border-top:0; }
.tr svg { width:96px; height:24px; overflow:visible; }
.tr polyline { fill:none; stroke:var(--ready); stroke-width:2; stroke-linejoin:round; stroke-linecap:round; } .tr circle { fill:var(--ready); }
.tr .tv { font-variant-numeric:tabular-nums; color:var(--muted); white-space:nowrap; } .tr .tv b { color:var(--fg); }
.tr .td { text-align:right; font-size:12px; }
.focus { border-left:4px solid var(--down); }
footer { text-align:center; margin-top:4px; }
@media (max-width:520px) { .headline { grid-template-columns:repeat(2, minmax(0,1fr)); } .two { grid-template-columns:1fr; }
  .day .chip { font-size:9px; } }
"""


# ---------------------------------------------------------------- build

def build_report(end):
    sv = build("sheets", "v4", credentials=credentials(), cache_discovery=False)
    oura, garmin = by_date(tab(sv, "Oura")), by_date(tab(sv, "Garmin"))
    acts = with_oura_workouts(tab(sv, "Activities"), tab(sv, "Oura Workouts"))
    rounds, holes = tab(sv, "Golf Rounds"), tab(sv, "Golf Holes")
    log = load_workout_log()

    days = week_days(end)
    weeks = {k: week_days(end - dt.timedelta(days=7 * k)) for k in range(12)}
    stats = {k: week_stats(d, oura, garmin, acts, log) for k, d in weeks.items()}
    for k in stats:
        stats[k]["days"] = weeks[k]
    s, p = stats[0], stats[1]

    ever_weighed = any(nz(r.get("Weight (g)")) for d, r in garmin.items() if d <= days[-1])
    goals = goal_results(s, ever_weighed)
    streaks = {}
    for i, (key, *_rest) in enumerate(goals):
        hits = [goal_results(stats[k], ever_weighed)[i][2] for k in range(12)]
        if hits[0] is None:
            continue
        if hits[0]:
            n = next((j for j, h in enumerate(hits) if not h), len(hits))
            streaks[key] = f"🔥 {n} wk{'s' if n != 1 else ''}"
        else:
            streaks[key] = f"hit {sum(1 for h in hits[:4] if h)} of last 4"
    if goals[3][2] is False and stats[3]["sleep_h"] and s["sleep_h"] and s["sleep_h"] > stats[3]["sleep_h"]:
        streaks["sleep"] = f"↑ {round((s['sleep_h'] - stats[3]['sleep_h']) * 60)} min in 4 wks"

    bests, stalled = strength_progress(log, days)
    nxt = next_program_day([r for r in log if r["date"] <= days[-1]])
    golf_wk, golf_last = golf_rounds(rounds, holes, days)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    archive = sorted((f.stem for f in OUT_DIR.glob("????-??-??.html") if f.stem != days[-1]), reverse=True)
    page = render(end, s, p, [stats[k] for k in (3, 2, 1, 0)], goals, streaks, bests, stalled, nxt,
                  golf_wk, golf_last, days, oura, garmin, acts, log, pending_items(), archive)
    path = OUT_DIR / f"{days[-1]}.html"
    path.write_text(page)
    headline = (f"{s['sessions']} sessions · {hm(s['train_min'] / 60)} training · "
                f"HRV {fmt_int(s['hrv_o'])} ms (Oura) · sleep {hm(s['sleep_h'])} (Oura) · "
                f"goals {sum(1 for g in goals if g[2])}/{sum(1 for g in goals if g[2] is not None)}")
    return path, headline, days


def notify(headline, days):
    topic = CONFIG.get("ntfy_topic")
    if not topic:
        return
    # HTTP headers are latin-1: plain hyphen here (the body below can be any UTF-8).
    title = f"Weekly report: {dt.date.fromisoformat(days[0]):%b %-d} - {dt.date.fromisoformat(days[-1]):%b %-d}"
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=headline.encode(), method="POST")
    req.add_header("Title", title)
    req.add_header("Tags", "bar_chart")
    if PUBLIC_URL:
        req.add_header("Click", PUBLIC_URL)
    urllib.request.urlopen(req, timeout=20).read()


def main():
    ap = argparse.ArgumentParser(description="Weekly fitness report")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build the report for the Sun-Sat week ending --end (default: last Saturday)")
    b.add_argument("--end", help="YYYY-MM-DD, a Saturday")
    b.add_argument("--notify", action="store_true", help="send the ntfy push with the headline")
    a = ap.parse_args()
    today = dt.datetime.now(TZ).date()
    end = dt.date.fromisoformat(a.end) if a.end else today - dt.timedelta(days=(today.weekday() + 2) % 7 or 7)
    path, headline, days = build_report(end)
    if a.notify:
        notify(headline, days)
    print(json.dumps({"saved": str(path), "week": f"{days[0]}..{days[-1]}", "headline": headline,
                      "notified": bool(a.notify)}, indent=2))


if __name__ == "__main__":
    main()

"""Fitness_Program_Log.xlsx (OneDrive) for Claude Code on the Pi.

Workflow: pull -> read/edit data/Fitness_Program_Log.xlsx with openpyxl -> push.
push refuses to overwrite if the OneDrive copy changed since the last pull.

Examples (run from ~/kitchen-dashboard):
  .venv/bin/python tools/workout.py find                    # locate the file in OneDrive
  .venv/bin/python tools/workout.py pull                    # download fresh copy + summary
  .venv/bin/python tools/workout.py show "Workout Log" --last 15
  .venv/bin/python tools/workout.py show "Workout Templates" --find "Pull"
  .venv/bin/python tools/workout.py day "Pull #1"           # template + last logged session
  .venv/bin/python tools/workout.py log --date 2026-11-02 --round 2 --day "Legs #1" --rows '[{"Exercise": "RDL", ...}]'
  .venv/bin/python tools/workout.py use-rounds              # one-time: Week column -> Round (done 2026-12-09)

Rounds: one round = one pass through all 8 program days (Pull #1 ... Arms & Weak Points #2).
Block 1 is 5 rounds, then Block 2. (The column used to be called "Week"; --week still works.)
  .venv/bin/python tools/workout.py push                    # upload edits (guarded)
"""
import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CONFIG = json.loads((BASE / "config.json").read_text())
REMOTE = CONFIG.get("workout_log_remote", "onedrive:Fitness_Program_Log.xlsx")
DATA = BASE / "data"
LOCAL = DATA / "Fitness_Program_Log.xlsx"
STATE = DATA / ".workout_pull.json"
BACKUPS = DATA / "backups"
DRAFT = DATA / "in_progress_workout.json"   # a session being tracked set by set (survives restarts)


def round_label(v) -> str:
    """'2', 'Round 2', 'Week 2' -> 'Round 2'."""
    digits = "".join(ch for ch in str(v) if ch.isdigit())
    return f"Round {digits}" if digits else str(v)


def round_of(row: dict):
    return row.get("Round", row.get("Week"))
RCLONE = shutil.which("rclone") or "/usr/bin/rclone"


def rclone(*args, capture=True):
    r = subprocess.run([RCLONE, *args], capture_output=capture, text=True)
    if r.returncode != 0:
        sys.exit(f"rclone failed: {' '.join(args)}\n{r.stderr.strip()}")
    return r.stdout


def remote_info() -> dict:
    name = REMOTE.split(":", 1)[1].rsplit("/", 1)[-1]
    r = subprocess.run([RCLONE, "lsjson", "--hash", REMOTE], capture_output=True, text=True)
    match = [f for f in json.loads(r.stdout or "[]") if f.get("Name") == name] if r.returncode == 0 else []
    if not match:
        sys.exit(f"Not found in OneDrive: {REMOTE}. Run 'workout.py find' and set workout_log_remote in config.json.")
    f = match[0]
    return {"size": f.get("Size"), "modtime": f.get("ModTime"), "hashes": f.get("Hashes", {})}


def summary():
    from openpyxl import load_workbook
    wb = load_workbook(LOCAL, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        header = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
        out.append({"tab": ws.title, "rows": ws.max_row, "columns": [h for h in header if h is not None]})
    return out


def cmd_find(_):
    out = rclone("lsf", "-R", "--files-only", "--exclude", "/Personal Vault/**", "--include", "*Fitness_Program_Log*", "onedrive:")
    print(json.dumps({"matches": [f"onedrive:{l}" for l in out.splitlines()], "configured": REMOTE}, indent=2))


def cmd_pull(_):
    DATA.mkdir(exist_ok=True)
    info = remote_info()
    rclone("copyto", REMOTE, str(LOCAL))
    STATE.write_text(json.dumps({**info, "pulled_at": dt.datetime.now().isoformat()}))
    print(json.dumps({"pulled": str(LOCAL), "onedrive_modified": info["modtime"], "tabs": summary()}, indent=2, default=str))


def cmd_push(_):
    if not LOCAL.exists() or not STATE.exists():
        sys.exit("Nothing to push. Run 'pull' first.")
    pulled = json.loads(STATE.read_text())
    now = remote_info()
    if (now["hashes"] or {"size": now["size"], "m": now["modtime"]}) != (pulled["hashes"] or {"size": pulled["size"], "m": pulled["modtime"]}):
        sys.exit("STOP: the OneDrive file changed since the last pull (probably edited in Excel). "
                 "Not uploading. Run 'pull' again, re-apply the edit, then push.")
    BACKUPS.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    rclone("copyto", REMOTE, str(BACKUPS / f"Fitness_Program_Log-{stamp}.xlsx"))  # pre-upload backup
    for old in sorted(BACKUPS.glob("*.xlsx"))[:-20]:
        old.unlink()
    rclone("copyto", str(LOCAL), REMOTE)
    STATE.write_text(json.dumps({**remote_info(), "pulled_at": dt.datetime.now().isoformat()}))
    print(json.dumps({"pushed": REMOTE, "backup": f"data/backups/Fitness_Program_Log-{stamp}.xlsx"}, indent=2))


def cmd_show(a):
    from openpyxl import load_workbook
    if not LOCAL.exists():
        sys.exit("Run 'pull' first.")
    src = Path(a.file) if a.file else LOCAL
    if a.file and not src.resolve().is_relative_to(BACKUPS.resolve()):
        sys.exit("--file must be inside data/backups/")
    wb = load_workbook(src, read_only=True, data_only=not a.formulas)
    if a.tab not in wb.sheetnames:
        sys.exit(f"No tab '{a.tab}'. Tabs: {wb.sheetnames}")
    rows = list(wb[a.tab].iter_rows(values_only=True))
    header_idx = next((i for i, r in enumerate(rows) if sum(c is not None for c in r) >= 2), 0)
    header = [str(h) if h is not None else f"col{i+1}" for i, h in enumerate(rows[header_idx])]
    body = [(header_idx + 2 + n, r) for n, r in enumerate(rows[header_idx + 1:]) if any(c is not None for c in r)]
    if a.find:
        body = [(n, r) for n, r in body if any(a.find.lower() in str(c).lower() for c in r if c is not None)]
    elif not a.all:
        body = body[-a.last:]
    data = [{"_row": n, **{h: (c.isoformat() if hasattr(c, "isoformat") else c) for h, c in zip(header, r) if c is not None}}
            for n, r in body]
    print(json.dumps(data, indent=2, default=str))


def _clean(v):
    return v.isoformat()[:10] if hasattr(v, "isoformat") else v


def _table(ws):
    """Header + non-empty body rows of a log-style tab, as (row_number, dict)."""
    rows = list(ws.iter_rows(values_only=True))
    hi = next((i for i, r in enumerate(rows) if sum(c is not None for c in r) >= 2), 0)
    header = [str(h) if h is not None else f"col{i+1}" for i, h in enumerate(rows[hi])]
    return [(hi + 2 + n, {h: _clean(c) for h, c in zip(header, r) if c is not None})
            for n, r in enumerate(rows[hi + 1:]) if any(c is not None for c in r)]


def cmd_day(a):
    """One program day: template exercises (with subs) + the most recent logged session of that day."""
    from openpyxl import load_workbook
    if not LOCAL.exists():
        sys.exit("Run 'pull' first.")
    wb = load_workbook(LOCAL, read_only=True, data_only=True)
    want = a.name.lower()

    # Templates: "BLOCK n: ..." rows, then a day-title row (only column A filled),
    # then an "Exercise" header row, then exercise rows.
    block, day, header, days = None, None, None, {}
    for r in wb["Workout Templates"].iter_rows(values_only=True):
        first = r[0] if r else None
        if first is None:
            continue
        rest_empty = all(c is None for c in r[1:])
        if str(first).upper().startswith("BLOCK"):
            block, day = str(first), None
        elif rest_empty:
            day = str(first)
        elif first == "Exercise":
            header = [str(h) for h in r]
        elif day and header:
            ex = {h: _clean(c) for h, c in zip(header, r) if c is not None and h not in ("Video", "Sub 1 Video", "Sub 2 Video")}
            days.setdefault((block, day), []).append(ex)

    matches = [k for k in days if want in k[1].lower() and (a.block is None or f"BLOCK {a.block}" in k[0].upper())]
    if not matches:
        sys.exit(f"No template day matching '{a.name}'. Days: {sorted({k[1] for k in days})}")
    block, day = matches[0]

    # Log: group rows of this day into sessions (by Round + Date, in sheet order).
    sessions = []
    for n, row in _table(wb["Workout Log"]):
        if want not in str(row.get("Day", "")).lower() or "Exercise" not in row:
            continue
        key = (round_of(row), row.get("Date"))
        if not sessions or sessions[-1]["key"] != key:
            sessions.append({"key": key, "rows": []})
        sessions[-1]["rows"].append({"_row": n, **{k: v for k, v in row.items() if k not in ("Round", "Week", "Day", "Date", "Video")}})

    last = sessions[-1] if sessions else None
    print(json.dumps({
        "block": block, "day": day,
        "exercises": days[(block, day)],
        "sessions_logged": [{"round": s["key"][0], "date": s["key"][1], "exercises": len(s["rows"])} for s in sessions],
        "last_session": {"round": last["key"][0], "date": last["key"][1], "rows": last["rows"]} if last else None,
    }, indent=2, default=str))


def chicago_today() -> dt.date:
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo(CONFIG.get("timezone", "America/Chicago"))).date()


def _check_not_future(date_text: str):
    """Refuse a session date after today in Chicago (a UTC date after 6-7 PM is already tomorrow)."""
    d = dt.date.fromisoformat(date_text)
    today = chicago_today()
    if d > today:
        sys.exit(f"Date {d} is after today in Chicago ({today}). Use the day the workout happened.")


def cmd_log(a):
    """Append one session to Workout Log, copying the formatting of the previous session.

    --rows is a JSON list of objects keyed by Workout Log column names, e.g.
    [{"Exercise": "RDL", "Suggested Reps": "8-10", "Working Sets": 3,
      "Set 1 Reps": 15, "Set 1 Weight": 135, "Notes": "..."}]
    Formula columns (Status) are copied from the previous session. Only edits the local file; run 'push' to upload.
    """
    from copy import copy
    from openpyxl import load_workbook
    from openpyxl.formula.translate import Translator
    if not LOCAL.exists() or not STATE.exists():
        sys.exit("Run 'pull' first.")
    _check_not_future(a.date)
    if a.rows_file:                      # a JSON list, or an in-progress draft {"done": [...]}
        src = json.loads(Path(a.rows_file).read_text())
        rows = src.get("done", []) if isinstance(src, dict) else src
    elif a.rows:
        rows = json.loads(a.rows)
    else:
        sys.exit("Give --rows JSON or --rows-file FILE.")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) and r.get("Exercise") for r in rows):
        sys.exit("--rows must be a non-empty JSON list of objects, each with an 'Exercise'.")
    date = dt.datetime.strptime(a.date, "%Y-%m-%d")

    wb = load_workbook(LOCAL)
    ws = wb["Workout Log"]
    header = [c.value for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(header) if h}
    bad = sorted({k for r in rows for k in r} - set(col))
    if bad:
        sys.exit(f"Unknown columns {bad}. Columns: {[h for h in header if h]}")

    def filled(r):
        return any(ws.cell(r, c).value is not None for c in range(1, len(header) + 1))

    last = max(r for r in range(1, ws.max_row + 1) if filled(r))
    # Previous session's day-title row: has Day but no Exercise.
    title = max(r for r in range(2, last + 1) if ws.cell(r, col["Day"]).value and not ws.cell(r, col["Exercise"]).value)
    styles = {"blank": title - 1, "title": title, "exercise": title + 1}

    def style_row(dst, kind):
        """Copy formatting, and any formulas (e.g. Status), from the matching row of the last session."""
        src = styles[kind]
        for c in range(1, len(header) + 1):
            s, d = ws.cell(src, c), ws.cell(dst, c)
            d._style = copy(s._style)
            if isinstance(s.value, str) and s.value.startswith("="):
                d.value = Translator(s.value, origin=s.coordinate).translate_formula(d.coordinate)
        if ws.row_dimensions[src].height:
            ws.row_dimensions[dst].height = ws.row_dimensions[src].height

    r = last + 1
    style_row(r, "blank")
    r += 1
    style_row(r, "title")
    rcol = "Round" if "Round" in col else "Week"
    rnd = round_label(a.round) if rcol == "Round" else a.round
    for k, v in (("Date", date), (rcol, rnd), ("Day", a.day)):
        ws.cell(r, col[k]).value = v
    added = []
    for row in rows:
        r += 1
        style_row(r, "exercise")
        for k, v in {"Date": date, rcol: rnd, "Day": a.day, **row}.items():
            ws.cell(r, col[k]).value = v
        added.append(r)

    for t in ws.tables.values():  # keep any Excel table covering the new rows
        start, end = t.ref.split(":")
        endcol = "".join(ch for ch in end if ch.isalpha())
        if int("".join(ch for ch in end if ch.isdigit())) >= last:
            t.ref = f"{start}:{endcol}{r}"

    wb.calculation.fullCalcOnLoad = True  # openpyxl drops cached formula results; Excel recomputes on open
    wb.save(LOCAL)
    cleared = None
    if a.rows_file and Path(a.rows_file).resolve() == DRAFT.resolve():
        DRAFT.unlink()                   # the in-progress draft is now in the log
        cleared = str(DRAFT)
    print(json.dumps({"saved": str(LOCAL), "title_row": last + 2, "exercise_rows": added,
                      "draft_cleared": cleared, "next": "review, then 'push' to upload"}, indent=2))


def cmd_track(a):
    """Add exercises to the Progress tab, copying the last row's formulas and formatting."""
    from copy import copy
    from openpyxl import load_workbook
    from openpyxl.formula.translate import Translator
    if not LOCAL.exists() or not STATE.exists():
        sys.exit("Run 'pull' first.")
    wb = load_workbook(LOCAL)
    ws = wb["Progress"]
    names = [ws.cell(r, 1).value for r in range(2, ws.max_row + 1)]
    last = max(r for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value)
    added, skipped = [], []
    for name in a.exercises:
        if name in names:
            skipped.append(name)
            continue
        dst = last + 1 + len(added)
        for c in range(1, ws.max_column + 1):
            s, d = ws.cell(last, c), ws.cell(dst, c)
            d._style = copy(s._style)
            if isinstance(s.value, str) and s.value.startswith("="):
                d.value = Translator(s.value, origin=s.coordinate).translate_formula(d.coordinate)
        ws.cell(dst, 1).value = name
        added.append({"row": dst, "exercise": name})
    if added:
        wb.calculation.fullCalcOnLoad = True
        wb.save(LOCAL)
    print(json.dumps({"added": added, "already_tracked": skipped, "next": "push to upload" if added else None}, indent=2))


def cmd_fill_date(a):
    """Fill BLANK Date cells in Workout Log rows FIRST..LAST (never overwrites a date)."""
    from copy import copy
    from openpyxl import load_workbook
    if not LOCAL.exists() or not STATE.exists():
        sys.exit("Run 'pull' first.")
    first, last = (int(x) for x in a.rows.split("-"))
    date = dt.datetime.strptime(a.date, "%Y-%m-%d")
    wb = load_workbook(LOCAL)
    ws = wb["Workout Log"]
    dcol = [c.value for c in ws[1]].index("Date") + 1
    fmt_src = next((ws.cell(r, dcol) for r in range(2, ws.max_row + 1)
                    if isinstance(ws.cell(r, dcol).value, dt.datetime)), None)
    filled, skipped = [], []
    for r in range(first, last + 1):
        cell = ws.cell(r, dcol)
        if cell.value is not None:
            skipped.append(r)
            continue
        if not any(ws.cell(r, c).value is not None for c in range(1, ws.max_column + 1)):
            continue  # blank spacer row
        cell.value = date
        if fmt_src is not None:
            cell.number_format = fmt_src.number_format
            cell.font, cell.alignment = copy(fmt_src.font), copy(fmt_src.alignment)
        filled.append(r)
    wb.calculation.fullCalcOnLoad = True
    wb.save(LOCAL)
    print(json.dumps({"filled_rows": filled, "already_had_date": skipped, "next": "push to upload"}, indent=2))


def cmd_set_date(a):
    """Change the Date on Workout Log rows FIRST..LAST, only if every non-blank row in the
    range is the --day session currently dated --from. Fixes a session logged on the wrong day."""
    from openpyxl import load_workbook
    if not LOCAL.exists() or not STATE.exists():
        sys.exit("Run 'pull' first.")
    first, last = (int(x) for x in a.rows.split("-"))
    old = dt.datetime.strptime(a.from_date, "%Y-%m-%d")
    new = dt.datetime.strptime(a.date, "%Y-%m-%d")
    wb = load_workbook(LOCAL)
    ws = wb["Workout Log"]
    head = [c.value for c in ws[1]]
    dcol, daycol = head.index("Date") + 1, head.index("Day") + 1
    rows = [r for r in range(first, last + 1)
            if any(ws.cell(r, c).value is not None for c in range(1, ws.max_column + 1))]
    bad = [r for r in rows if ws.cell(r, dcol).value != old or ws.cell(r, daycol).value != a.day]
    if not rows or bad:
        sys.exit(f"Rows {bad or 'none'} aren't '{a.day}' dated {a.from_date}. Nothing changed.")
    for r in rows:
        ws.cell(r, dcol).value = new  # keeps the cell's existing date format
    wb.calculation.fullCalcOnLoad = True
    wb.save(LOCAL)
    print(json.dumps({"changed_rows": rows, "from": a.from_date, "to": a.date, "day": a.day,
                      "next": "push to upload"}, indent=2))


def cmd_rename(a):
    """Rename an exercise everywhere it appears by exact name: Workout Log 'Exercise' cells and
    the Progress tab's column A (whose formulas key off that name)."""
    from openpyxl import load_workbook
    if not LOCAL.exists() or not STATE.exists():
        sys.exit("Run 'pull' first.")
    wb = load_workbook(LOCAL)
    changed = {}
    log = wb["Workout Log"]
    ecol = [c.value for c in log[1]].index("Exercise") + 1
    rows = [r for r in range(2, log.max_row + 1) if log.cell(r, ecol).value == a.old]
    for r in rows:
        log.cell(r, ecol).value = a.new
    changed["Workout Log rows"] = rows
    if "Progress" in wb.sheetnames:
        prog = wb["Progress"]
        prow = [r for r in range(2, prog.max_row + 1) if prog.cell(r, 1).value == a.old]
        if prow and any(prog.cell(r, 1).value == a.new for r in range(2, prog.max_row + 1)):
            sys.exit(f"'{a.new}' is already on the Progress tab; remove the duplicate by hand first. Nothing saved.")
        for r in prow:
            prog.cell(r, 1).value = a.new
        changed["Progress rows"] = prow
    if not any(changed.values()):
        sys.exit(f"No exercise named {a.old!r}. Nothing changed.")
    wb.calculation.fullCalcOnLoad = True
    wb.save(LOCAL)
    print(json.dumps({"renamed": a.old, "to": a.new, **changed, "next": "push to upload"}, indent=2))


def cmd_use_rounds(a):
    """One-time: rename the Workout Log 'Week' column to 'Round' and relabel 'Week N' values as 'Round N'.
    Keeps an Excel table's column name in sync so Excel doesn't 'repair' the file."""
    from openpyxl import load_workbook
    if not LOCAL.exists() or not STATE.exists():
        sys.exit("Run 'pull' first.")
    wb = load_workbook(LOCAL)
    ws = wb["Workout Log"]
    header = [c.value for c in ws[1]]
    if "Round" in header:
        sys.exit("Already uses 'Round'. Nothing changed.")
    if "Week" not in header:
        sys.exit(f"No 'Week' column. Columns: {header}")
    c = header.index("Week") + 1
    ws.cell(1, c).value = "Round"
    for t in ws.tables.values():
        for tc in t.tableColumns:
            if tc.name == "Week":
                tc.name = "Round"
    changed = 0
    for r in range(2, ws.max_row + 1):
        v = ws.cell(r, c).value
        if isinstance(v, str) and v.strip().lower().startswith("week"):
            ws.cell(r, c).value = round_label(v)
            changed += 1
    wb.calculation.fullCalcOnLoad = True
    wb.save(LOCAL)
    print(json.dumps({"renamed_column": "Week -> Round", "cells_relabeled": changed, "next": "push to upload"}, indent=2))


def cmd_clear_row(a):
    """Clear the values (and links) in one row, only if column A matches --expect."""
    from openpyxl import load_workbook
    if not LOCAL.exists() or not STATE.exists():
        sys.exit("Run 'pull' first.")
    wb = load_workbook(LOCAL)
    ws = wb[a.tab]
    if ws.cell(a.row, 1).value != a.expect:
        sys.exit(f"Row {a.row} column A is {ws.cell(a.row, 1).value!r}, not {a.expect!r}. Nothing changed.")
    for c in range(1, ws.max_column + 1):
        cell = ws.cell(a.row, c)
        cell.value = None
        cell.hyperlink = None
    wb.calculation.fullCalcOnLoad = True
    wb.save(LOCAL)
    print(json.dumps({"cleared": f"{a.tab} row {a.row}", "was": a.expect, "next": "push to upload"}, indent=2))


def main():
    p = argparse.ArgumentParser(description="Workout log (OneDrive xlsx)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("find").set_defaults(fn=cmd_find)
    sub.add_parser("pull").set_defaults(fn=cmd_pull)
    sub.add_parser("push").set_defaults(fn=cmd_push)
    s = sub.add_parser("show"); s.set_defaults(fn=cmd_show)
    s.add_argument("tab"); s.add_argument("--last", type=int, default=15)
    s.add_argument("--find"); s.add_argument("--all", action="store_true")
    s.add_argument("--formulas", action="store_true", help="show formulas instead of cached values")
    s.add_argument("--file", help="read a backup in data/backups/ instead of the pulled copy")
    d = sub.add_parser("day", help='template + last logged session for one day, e.g. day "Pull #1"')
    d.set_defaults(fn=cmd_day); d.add_argument("name"); d.add_argument("--block", type=int)
    lg = sub.add_parser("log", help="append a session to Workout Log (local file; then push)")
    lg.set_defaults(fn=cmd_log)
    lg.add_argument("--date", required=True, help="YYYY-MM-DD")
    lg.add_argument("--round", "--week", dest="round", required=True, help="program round, e.g. 2 or 'Round 2'")
    lg.add_argument("--day", required=True)
    lg.add_argument("--rows", help="JSON list of row objects keyed by column name")
    lg.add_argument("--rows-file", help=f"read rows from a JSON file instead (a list, or a draft with 'done'); "
                                        f"{DRAFT.relative_to(BASE)} is deleted after logging")
    tr = sub.add_parser("track", help="add exercise names to the Progress tab (local file; then push)")
    tr.set_defaults(fn=cmd_track); tr.add_argument("exercises", nargs="+")
    fd = sub.add_parser("fill-date", help="fill blank Date cells in Workout Log rows, e.g. --rows 2-8")
    fd.set_defaults(fn=cmd_fill_date); fd.add_argument("--rows", required=True); fd.add_argument("--date", required=True)
    sd = sub.add_parser("set-date", help='move a session to another date, e.g. --rows 88-94 --from 2026-11-15 --date 2026-11-14 --day "Legs #2"')
    sd.set_defaults(fn=cmd_set_date); sd.add_argument("--rows", required=True)
    sd.add_argument("--from", dest="from_date", required=True); sd.add_argument("--date", required=True)
    sd.add_argument("--day", required=True)
    sub.add_parser("use-rounds", help="one-time: Workout Log 'Week' column -> 'Round'").set_defaults(fn=cmd_use_rounds)
    rn = sub.add_parser("rename", help='rename an exercise in Workout Log + Progress, e.g. rename "Old Name" "New Name"')
    rn.set_defaults(fn=cmd_rename); rn.add_argument("old"); rn.add_argument("new")
    cr = sub.add_parser("clear-row", help="clear one row's values if column A matches --expect")
    cr.set_defaults(fn=cmd_clear_row); cr.add_argument("tab"); cr.add_argument("row", type=int)
    cr.add_argument("--expect", required=True)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()

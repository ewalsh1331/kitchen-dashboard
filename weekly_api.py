"""Weekly report pages built by tools/weekly_report.py (data/weekly/YYYY-MM-DD.html, the week's Saturday).

Hooked in from app.py with:  import weekly_api; weekly_api.register(app)
GET /weekly               -> the latest report
GET /weekly/YYYY-MM-DD    -> a past week (by its Saturday)
"""
import re
from pathlib import Path

from flask import abort, send_from_directory

DIR = Path(__file__).resolve().parent / "data" / "weekly"


def register(app):
    @app.route("/weekly")
    def weekly_latest():
        files = sorted(DIR.glob("????-??-??.html"))
        if not files:
            return "<p style='font:18px system-ui;padding:24px'>No weekly report yet. The first one is built Sunday morning.</p>"
        return send_from_directory(DIR, files[-1].name, max_age=0)

    @app.route("/weekly/<day>")
    def weekly_day(day):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or not (DIR / f"{day}.html").exists():
            abort(404)
        return send_from_directory(DIR, f"{day}.html", max_age=0)

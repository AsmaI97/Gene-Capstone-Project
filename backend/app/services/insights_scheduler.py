"""
File: insights_scheduler.py
Purpose: Time-based scheduler helper for nightly insights runs.
Used by: startup scheduler loop in `main.py`.
"""

from __future__ import annotations

from datetime import datetime
from threading import Lock

from app.pipeline.insights_pipeline import run_insights_for_all_users

_LOCK = Lock()
_LAST_RUN_DAY: str | None = None


def run_due_nightly_insights() -> dict:
    """
    Runs once per day around 02:00 local time.
    """
    global _LAST_RUN_DAY
    now = datetime.now()
    today = now.date().isoformat()

    with _LOCK:
        if _LAST_RUN_DAY == today:
            return {"ran": False, "reason": "already_ran_today", "day": today}
        if now.hour != 2:
            return {"ran": False, "reason": "outside_schedule_window", "hour": now.hour}

        result = run_insights_for_all_users(triggered_by="nightly_scheduler")
        _LAST_RUN_DAY = today
        return {"ran": True, "day": today, "result": result}

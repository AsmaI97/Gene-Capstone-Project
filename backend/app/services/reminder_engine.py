"""
File: reminder_engine.py
Purpose: Medication reminder dispatch and recent reminder event tracking.
Used by: medication routes and scheduler loop in `main.py`.
"""

from collections import deque
from datetime import datetime
from threading import Lock
from typing import Optional

from app.repositories.data_repo import get_supabase

_LOCK = Lock()
_DISPATCHED_KEYS: set[str] = set()
_DISPATCHED_DAY: Optional[str] = None
_RECENT_EVENTS: deque[dict] = deque(maxlen=500)


def _today_str() -> str:
    return datetime.now().date().isoformat()


def _now_hhmm() -> str:
    return datetime.now().strftime("%H:%M")


def _normalize_dispatch_state(today: str) -> None:
    global _DISPATCHED_DAY
    if _DISPATCHED_DAY != today:
        _DISPATCHED_KEYS.clear()
        _DISPATCHED_DAY = today


def _fetch_due_medications(target_time: str, user_id: Optional[str] = None) -> list[dict]:
    sb = get_supabase()
    query = (
        sb.table("medications")
        .select("id,user_id,name_ar,dose,frequency,reminder_time,reminder_enabled,end_date")
        .eq("reminder_enabled", True)
        .eq("reminder_time", target_time)
        .is_("end_date", "null")
    )
    if user_id:
        query = query.eq("user_id", user_id)
    res = query.execute()
    return res.data or []


def dispatch_due_medication_reminders(
    at: Optional[str] = None,
    user_id: Optional[str] = None,
    source: str = "scheduler",
) -> dict:
    """
    Collect due reminders and emit one notification event per medication/day/time.
    Events are stored in memory for connector services (web/mobile push workers).
    """
    target_time = at or _now_hhmm()
    today = _today_str()
    due_rows = _fetch_due_medications(target_time=target_time, user_id=user_id)
    dispatched_events: list[dict] = []

    with _LOCK:
        _normalize_dispatch_state(today)
        for med in due_rows:
            key = f"{today}:{target_time}:{med['id']}"
            if key in _DISPATCHED_KEYS:
                continue

            event = {
                "event_id": f"rem_{today}_{target_time}_{med['id']}",
                "type": "medication_reminder",
                "source": source,
                "scheduled_time": target_time,
                "date": today,
                "user_id": med["user_id"],
                "medication_id": med["id"],
                "title": "Medication Reminder",
                "message": f"Time to take {med['name_ar']} {med.get('dose') or ''}".strip(),
                "payload": {
                    "name_ar": med.get("name_ar"),
                    "dose": med.get("dose"),
                    "frequency": med.get("frequency"),
                },
                "created_at": datetime.now().isoformat(),
            }
            _DISPATCHED_KEYS.add(key)
            _RECENT_EVENTS.appendleft(event)
            dispatched_events.append(event)

    return {
        "source": source,
        "at": target_time,
        "date": today,
        "checked": len(due_rows),
        "dispatched": len(dispatched_events),
        "events": dispatched_events,
    }


def get_recent_reminder_events(
    user_id: Optional[str] = None,
    limit: int = 50,
) -> list[dict]:
    events = list(_RECENT_EVENTS)
    if user_id:
        events = [e for e in events if e.get("user_id") == user_id]
    return events[:limit]

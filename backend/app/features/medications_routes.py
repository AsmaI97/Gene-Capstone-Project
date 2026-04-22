"""
File: medications_routes.py
Purpose: Medication CRUD, adherence logging, and refill/reminder endpoints.
Used by: medication UI, adherence tracking, and reminder features.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.pipeline.chat_pipeline import run_index_pipeline
from app.api.auth_dependencies import get_current_user_id, require_same_user, row_belongs_to_user
from app.features.common import trigger_insights_refresh
from app.repositories.data_repo import get_supabase
from app.services.reminder_engine import dispatch_due_medication_reminders, get_recent_reminder_events

router = APIRouter()


class CreateMedicationRequest(BaseModel):
    name_ar: str
    name_en: Optional[str] = None
    dose: str
    frequency: str
    start_date: str
    reason: Optional[str] = None
    end_date: Optional[str] = None
    refill_cycle_days: Optional[int] = None
    reminder_time: Optional[str] = None
    reminder_enabled: bool = True


class MedicationAdherenceRequest(BaseModel):
    status: str
    logged_date: Optional[str] = None


class MedicationReminderUpdateRequest(BaseModel):
    reminder_time: Optional[str] = None
    reminder_enabled: Optional[bool] = None
    refill_cycle_days: Optional[int] = None


@router.get("/medications/{user_id}")
def get_medications(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    res = sb.table("medications").select("*").eq("user_id", user_id).order("start_date", desc=True).execute()
    return res.data


@router.post("/medications/{user_id}")
def add_medication(
    user_id: str,
    body: CreateMedicationRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    med_id = f"med_{uuid.uuid4().hex[:12]}"
    res = sb.table("medications").insert(
        {
            "id": med_id,
            "user_id": user_id,
            "name_ar": body.name_ar,
            "name_en": body.name_en or "",
            "dose": body.dose,
            "frequency": body.frequency,
            "start_date": body.start_date,
            "end_date": body.end_date,
            "reason": body.reason,
            "refill_cycle_days": body.refill_cycle_days,
            "reminder_time": body.reminder_time,
            "reminder_enabled": body.reminder_enabled,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    ).execute()

    if not res.data:
        raise HTTPException(status_code=500, detail="فشل إضافة الدواء")

    refresh = trigger_insights_refresh(user_id, source="medication_write")
    run_index_pipeline(user_id)
    return {"med_id": med_id, "message": f"تم إضافة {body.name_ar}", "insights_refreshed": refresh}


@router.get("/medications/{user_id}/adherence/today")
def get_today_adherence(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    today = date.today().isoformat()
    res = (
        sb.table("medication_adherence")
        .select("medication_id,status,logged_date")
        .eq("user_id", user_id)
        .eq("logged_date", today)
        .execute()
    )
    return {"date": today, "entries": res.data or []}


@router.post("/medications/{med_id}/adherence")
def log_medication_adherence(
    med_id: str,
    body: MedicationAdherenceRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    if body.status not in {"taken", "skipped"}:
        raise HTTPException(status_code=400, detail="status must be 'taken' or 'skipped'")
    if not row_belongs_to_user("medications", med_id, current_user_id):
        raise HTTPException(status_code=404, detail="Medication not found")

    logged_date = body.logged_date or date.today().isoformat()
    sb = get_supabase()
    existing = (
        sb.table("medication_adherence")
        .select("id")
        .eq("user_id", current_user_id)
        .eq("medication_id", med_id)
        .eq("logged_date", logged_date)
        .limit(1)
        .execute()
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    if existing.data:
        row_id = existing.data[0]["id"]
        sb.table("medication_adherence").update({"status": body.status, "updated_at": now_iso}).eq("id", row_id).execute()
    else:
        sb.table("medication_adherence").insert(
            {
                "id": f"adh_{uuid.uuid4().hex[:12]}",
                "user_id": current_user_id,
                "medication_id": med_id,
                "status": body.status,
                "logged_date": logged_date,
                "created_at": now_iso,
                "updated_at": now_iso,
            }
        ).execute()

    return {"message": "Adherence updated", "medication_id": med_id, "status": body.status, "logged_date": logged_date}


@router.patch("/medications/{med_id}/reminder")
def update_medication_reminder(
    med_id: str,
    body: MedicationReminderUpdateRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    if not row_belongs_to_user("medications", med_id, current_user_id):
        raise HTTPException(status_code=404, detail="Medication not found")
    patch: dict = {}
    if body.reminder_time is not None:
        patch["reminder_time"] = body.reminder_time
    if body.reminder_enabled is not None:
        patch["reminder_enabled"] = body.reminder_enabled
    if body.refill_cycle_days is not None:
        patch["refill_cycle_days"] = body.refill_cycle_days
    if not patch:
        raise HTTPException(status_code=400, detail="No reminder fields provided")

    sb = get_supabase()
    sb.table("medications").update(patch).eq("id", med_id).execute()
    return {"message": "Reminder configuration updated", "medication_id": med_id, "updates": patch}


@router.get("/reminders/{user_id}/due")
def get_due_reminders(
    user_id: str,
    at: Optional[str] = None,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    target_time = at or datetime.now().strftime("%H:%M")
    sb = get_supabase()
    res = (
        sb.table("medications")
        .select("id,name_ar,dose,frequency,reminder_time,reminder_enabled")
        .eq("user_id", user_id)
        .eq("reminder_enabled", True)
        .eq("reminder_time", target_time)
        .is_("end_date", "null")
        .execute()
    )
    return {"at": target_time, "count": len(res.data or []), "medications": res.data or []}


@router.post("/notifications/reminders/dispatch/{user_id}")
def dispatch_user_due_reminders(
    user_id: str,
    at: Optional[str] = None,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    return dispatch_due_medication_reminders(at=at, user_id=user_id, source="manual")


@router.get("/notifications/reminders/events/{user_id}")
def list_user_reminder_events(
    user_id: str,
    limit: int = 50,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    safe_limit = min(max(limit, 1), 200)
    return {"count": safe_limit, "events": get_recent_reminder_events(user_id=user_id, limit=safe_limit)}


@router.patch("/medications/{med_id}/refill")
def refill_medication(med_id: str, current_user_id: str = Depends(get_current_user_id)):
    if not row_belongs_to_user("medications", med_id, current_user_id):
        raise HTTPException(status_code=404, detail="Medication not found")
    sb = get_supabase()
    today = date.today().isoformat()
    sb.table("medications").update({"last_refill_date": today}).eq("id", med_id).execute()
    user_res = sb.table("medications").select("user_id").eq("id", med_id).limit(1).execute()
    owner_id = user_res.data[0]["user_id"] if user_res.data else current_user_id
    refresh = trigger_insights_refresh(owner_id, source="medication_refill")
    run_index_pipeline(owner_id)
    return {"message": "تم تجديد الدواء", "date": today, "insights_refreshed": refresh}


@router.delete("/medications/{med_id}")
def stop_medication(med_id: str, current_user_id: str = Depends(get_current_user_id)):
    if not row_belongs_to_user("medications", med_id, current_user_id):
        raise HTTPException(status_code=404, detail="Medication not found")
    sb = get_supabase()
    today = date.today().isoformat()
    sb.table("medications").update({"end_date": today}).eq("id", med_id).execute()
    user_res = sb.table("medications").select("user_id").eq("id", med_id).limit(1).execute()
    owner_id = user_res.data[0]["user_id"] if user_res.data else current_user_id
    refresh = trigger_insights_refresh(owner_id, source="medication_stop")
    run_index_pipeline(owner_id)
    return {"message": "تم إيقاف الدواء", "end_date": today, "insights_refreshed": refresh}
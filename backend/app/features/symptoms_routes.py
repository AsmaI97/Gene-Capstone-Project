"""
File: symptoms_routes.py
Purpose: Symptom logging and retrieval endpoints.
Used by: frontend symptom tracking views and insights trigger flow.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.pipeline.chat_pipeline import run_index_pipeline
from app.api.auth_dependencies import get_current_user_id, require_same_user
from app.features.common import trigger_insights_refresh
from app.repositories.data_repo import get_supabase

router = APIRouter()


class CreateSymptomRequest(BaseModel):
    name_ar: str
    name_en: Optional[str] = None
    date: str
    severity: int
    duration: Optional[str] = None
    notes: Optional[str] = None


@router.get("/symptoms/{user_id}")
def get_symptoms(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    res = sb.table("symptoms").select("*").eq("user_id", user_id).order("date", desc=True).execute()
    return res.data


@router.post("/symptoms/{user_id}")
def add_symptom(
    user_id: str,
    body: CreateSymptomRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    sym_id = f"sym_{uuid.uuid4().hex[:12]}"
    res = sb.table("symptoms").insert(
        {
            "id": sym_id,
            "user_id": user_id,
            "name_ar": body.name_ar,
            "name_en": body.name_en or "",
            "date": body.date,
            "severity": body.severity,
            "duration": body.duration,
            "notes": body.notes,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    ).execute()
    if not res.data:
        raise HTTPException(status_code=500, detail="فشل تسجيل العرض")

    refresh = trigger_insights_refresh(user_id, source="symptom_write")
    from app.pipeline.chat_pipeline import run_index_pipeline
    return {"sym_id": sym_id, "message": f"تم تسجيل {body.name_ar}", "insights_refreshed": refresh}
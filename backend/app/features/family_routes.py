"""
File: family_routes.py
Purpose: Family history condition CRUD and risk recalculation endpoints.
Used by: frontend family history views and downstream insights logic.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.pipeline.chat_pipeline import run_index_pipeline
from app.api.auth_dependencies import get_current_user_id, require_same_user, row_belongs_to_user
from app.features.common import recalculate_family_risk
from app.repositories.data_repo import get_supabase

router = APIRouter()


class CreateFamilyConditionRequest(BaseModel):
    member: str
    condition_ar: str
    condition_en: Optional[str] = None
    onset_age: Optional[int] = None
    status: str = "active"


class UpdateFamilyConditionRequest(BaseModel):
    member: Optional[str] = None
    condition_ar: Optional[str] = None
    condition_en: Optional[str] = None
    onset_age: Optional[int] = None
    status: Optional[str] = None


@router.get("/family/{user_id}")
def get_family(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    res = sb.table("family_conditions").select("*").eq("user_id", user_id).execute()
    return res.data


@router.post("/family/{user_id}")
def add_family_condition(
    user_id: str,
    body: CreateFamilyConditionRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    fam_id = f"fam_{uuid.uuid4().hex[:12]}"
    res = sb.table("family_conditions").insert(
        {
            "id": fam_id,
            "user_id": user_id,
            "member": body.member,
            "condition_ar": body.condition_ar,
            "condition_en": body.condition_en or "",
            "onset_age": body.onset_age,
            "status": body.status,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    ).execute()
    if not res.data:
        raise HTTPException(status_code=500, detail="فشل إضافة الحالة العائلية")

    recalc = recalculate_family_risk(user_id)
    run_index_pipeline(user_id)
    return {"fam_id": fam_id, "message": f"تم إضافة {body.condition_ar}", "risk_recalculated": recalc}


@router.patch("/family/{fam_id}")
def update_family_condition(
    fam_id: str,
    body: UpdateFamilyConditionRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    if not row_belongs_to_user("family_conditions", fam_id, current_user_id):
        raise HTTPException(status_code=404, detail="Family condition not found")

    patch: dict = {}
    if body.member is not None:
        patch["member"] = body.member
    if body.condition_ar is not None:
        patch["condition_ar"] = body.condition_ar
    if body.condition_en is not None:
        patch["condition_en"] = body.condition_en
    if body.onset_age is not None:
        patch["onset_age"] = body.onset_age
    if body.status is not None:
        patch["status"] = body.status
    if not patch:
        raise HTTPException(status_code=400, detail="No update fields provided")

    sb = get_supabase()
    sb.table("family_conditions").update(patch).eq("id", fam_id).execute()
    recalc = recalculate_family_risk(current_user_id)
    return {"fam_id": fam_id, "message": "تم تحديث الحالة العائلية", "updates": patch, "risk_recalculated": recalc}


@router.delete("/family/{fam_id}")
def delete_family_condition(fam_id: str, current_user_id: str = Depends(get_current_user_id)):
    if not row_belongs_to_user("family_conditions", fam_id, current_user_id):
        raise HTTPException(status_code=404, detail="Family condition not found")
    sb = get_supabase()
    row = sb.table("family_conditions").select("user_id").eq("id", fam_id).limit(1).execute()
    owner_id = row.data[0]["user_id"] if row.data else current_user_id
    sb.table("family_conditions").delete().eq("id", fam_id).execute()
    recalc = recalculate_family_risk(owner_id)
    return {"message": "تم الحذف", "risk_recalculated": recalc}
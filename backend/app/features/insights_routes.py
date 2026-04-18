"""
File: insights_routes.py
Purpose: Insight retrieval, manual run, and dismiss actions.
Used by: frontend insights feed and backend troubleshooting flows.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth_dependencies import get_current_user_id, require_same_user, row_belongs_to_user
from app.pipeline.insights_pipeline import run_insights_pipeline
from app.repositories.data_repo import get_supabase

router = APIRouter()


@router.get("/insights/{user_id}")
def get_insights(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    res = (
        sb.table("insights")
        .select("*")
        .eq("user_id", user_id)
        .eq("is_dismissed", False)
        .order("created_at", desc=True)
        .execute()
    )
    return res.data


@router.patch("/insights/{ins_id}/dismiss")
def dismiss_insight(ins_id: str, current_user_id: str = Depends(get_current_user_id)):
    if not row_belongs_to_user("insights", ins_id, current_user_id):
        raise HTTPException(status_code=404, detail="Insight not found")
    sb = get_supabase()
    sb.table("insights").update({"is_dismissed": True}).eq("id", ins_id).execute()
    return {"message": "تم إخفاء الـ insight"}


@router.post("/insights/run/{user_id}")
def run_insights(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    require_same_user(user_id, current_user_id)
    return run_insights_pipeline(user_id, triggered_by="manual_api")

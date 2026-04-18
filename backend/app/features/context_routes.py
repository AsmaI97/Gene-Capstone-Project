"""
File: context_routes.py
Purpose: Exposes assembled patient context for timeline/debug views.
Used by: frontend context/timeline rendering and integration testing.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth_dependencies import get_current_user_id, require_same_user
from app.repositories.data_repo import get_patient_context
from app.services.model2_rag.assembler import assemble

router = APIRouter()


@router.get("/context/{user_id}")
def get_context(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    require_same_user(user_id, current_user_id)
    context = get_patient_context(user_id)
    if not context:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")

    context = assemble(context)
    return {
        "user": context.user.model_dump(),
        "lab_records_count": len(context.lab_records),
        "medications_count": len(context.medications),
        "symptoms_count": len(context.symptoms),
        "family_count": len(context.family_conditions),
        "timeline_count": len(context.timeline),
        "series_count": len(context.parameter_series),
        "timeline": [{"date": str(e.date), "type": e.type.value, "title": e.title} for e in context.timeline],
        "series": [
            {"parameter": s.parameter_name, "trend": s.trend.value, "summary": s.trend_summary_ar}
            for s in context.parameter_series
        ],
    }

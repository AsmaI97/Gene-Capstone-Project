"""
File: records_routes.py
Purpose: Lab records CRUD and VLM extraction upload endpoints.
Used by: frontend records pages and upload/extract workflows.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.api.auth_dependencies import get_current_user_id, require_same_user
from app.features.common import trigger_insights_refresh
from app.repositories.data_repo import get_supabase
from app.services.model1_extraction.exceptions import (
    ExtractionConfigError,
    ExtractionProviderError,
    ExtractionRequestError,
    ExtractionResponseParseError,
    ExtractionValidationError,
)
from app.services.model1_extraction.vlm_engine import extract_convert_store_lab_report

router = APIRouter()


@router.get("/records/{user_id}")
def get_records(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    res = sb.table("lab_records").select("*").eq("user_id", user_id).order("test_date", desc=True).execute()
    return res.data


@router.get("/records/{user_id}/{record_id}")
def get_record_detail(
    user_id: str,
    record_id: str,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    res = (
        sb.table("lab_records")
        .select("*")
        .eq("id", record_id)
        .eq("user_id", user_id)
        .single()
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="التحليل غير موجود")
    return res.data


@router.post("/records/{user_id}/extract")
async def extract_record_from_image(
    user_id: str,
    file: UploadFile = File(...),
    extra_instructions: Optional[str] = Form(None),
    context: Optional[str] = Form(None),
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    checklist: list[dict] = []

    def progress(step_id: str, label: str) -> None:
        checklist.append({"id": step_id, "label": label, "done": True})

    raw_bytes = await file.read()
    content_type = file.content_type or ""
    progress("read_upload", "Read uploaded lab image")

    try:
        records = await extract_convert_store_lab_report(
            user_id=user_id,
            image_bytes=raw_bytes,
            content_type=content_type,
            extra_instructions=extra_instructions,
            context=context,
            progress_callback=progress,
        )
    except ExtractionRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ExtractionValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ExtractionResponseParseError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ExtractionProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ExtractionConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    refresh = trigger_insights_refresh(user_id, source="lab_report_extract")
    return {
        "message": "Lab report extracted and saved",
        "saved_records": len(records),
        "records": [r.model_dump(mode="json") for r in records],
        "checklist": checklist,
        "insights_refreshed": refresh,
    }

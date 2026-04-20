"""
File: records_routes.py
Purpose: Lab records CRUD and VLM extraction upload endpoints.
Used by: frontend records pages and upload/extract workflows.
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.api.auth_dependencies import get_current_user_id, require_same_user, row_belongs_to_user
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

logger = logging.getLogger(__name__)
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


@router.delete("/records/{user_id}/{record_id}")
def delete_lab_record(
    user_id: str,
    record_id: str,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    if not row_belongs_to_user("lab_records", record_id, user_id):
        raise HTTPException(status_code=404, detail="التحليل غير موجود")
    sb = get_supabase()
    sb.table("lab_records").delete().eq("id", record_id).eq("user_id", user_id).execute()
    refresh = trigger_insights_refresh(user_id, source="lab_record_delete")
    return {"message": "تم حذف التقرير", "insights_refreshed": refresh}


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
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    fname = (file.filename or "").lower()
    if not content_type or content_type == "application/octet-stream":
        if fname.endswith(".pdf"):
            content_type = "application/pdf"
        elif fname.endswith(".png"):
            content_type = "image/png"
        elif fname.endswith(".jpg") or fname.endswith(".jpeg"):
            content_type = "image/jpeg"
        elif fname.endswith(".webp"):
            content_type = "image/webp"
        elif fname.endswith(".tif") or fname.endswith(".tiff"):
            content_type = "image/tiff"
        elif fname.endswith(".bmp"):
            content_type = "image/bmp"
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
        logger.warning("POST /records/.../extract validation failed: %s", exc)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ExtractionResponseParseError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ExtractionProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ExtractionConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not records:
        logger.warning(
            "POST /records/.../extract: zero rows saved after VLM (user_id=%s). "
            "Usually missing numeric value, unit, or unparsed reference range per test.",
            user_id,
        )
        raise HTTPException(
            status_code=422,
            detail=(
                "لم يُحفظ أي صف نتائج رقمية. قد تكون الصورة غير واضحة، أو التقرير بدون قيم/مدى مرجعي، "
                "أو النموذج غير مدعوم. جرّب صورة أوضح أو لوحة تحاليل قياسية. "
                "(No quantified rows parsed; check image clarity and reference ranges.)"
            ),
        )

    refresh = trigger_insights_refresh(user_id, source="lab_report_extract")
    return {
        "message": "Lab report extracted and saved",
        "saved_records": len(records),
        "records": [r.model_dump(mode="json") for r in records],
        "checklist": checklist,
        "insights_refreshed": refresh,
    }

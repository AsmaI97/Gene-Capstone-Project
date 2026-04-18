"""
chat_routes.py
==============
Model 2 — API Endpoints

Endpoints:
  POST /ai/chat/{user_id}              ← سؤال → إجابة Claude
  POST /ai/embeddings/index/{user_id}  ← بناء embeddings
  GET  /ai/chat/history/{user_id}      ← سجل المحادثات
  GET  /ai/chat/suggestions/{user_id}  ← أسئلة مقترحة
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from app.pipeline.chat_pipeline import run_chat_pipeline, run_index_pipeline
from app.repositories.data_repo import get_supabase
from app.api.auth_dependencies import get_current_user_id, require_same_user

router = APIRouter(prefix="/ai", tags=["Model 2 — RAG Chat"])


class ChatRequest(BaseModel):
    question: str
    session_id: Optional[str] = None


@router.post("/chat/{user_id}")
def chat(
    user_id: str,
    body: ChatRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    if not body.question.strip():
        raise HTTPException(status_code=400, detail="السؤال فارغ")

    result = run_chat_pipeline(
        user_id=user_id,
        question=body.question,
        session_id=body.session_id,
    )
    if "error" in result:
        if result["error"] == "user_not_found":
            raise HTTPException(status_code=404, detail=result["response_text"])
        if result["error"] == "insufficient_data":
            raise HTTPException(status_code=400, detail=result["response_text"])
    return result


@router.post("/embeddings/index/{user_id}")
def index_embeddings(
    user_id: str,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    result = run_index_pipeline(user_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/chat/history/{user_id}")
def get_chat_history(
    user_id: str,
    limit: int = 20,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    try:
        sb = get_supabase()
        res = (
            sb.table("chat_messages")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return res.data
    except Exception:
        return []


@router.get("/chat/suggestions/{user_id}")
def get_suggestions(
    user_id: str,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    try:
        sb = get_supabase()
        labs = (
            sb.table("lab_records")
            .select("test_type, test_date, abnormal_count")
            .eq("user_id", user_id)
            .order("test_date", desc=True)
            .limit(1)
            .execute()
        )
        meds = (
            sb.table("medications")
            .select("name_ar")
            .eq("user_id", user_id)
            .is_("end_date", "null")
            .execute()
        )

        suggestions = ["ما الذي تغير منذ آخر تحليل؟"]
        if labs.data:
            lab = labs.data[0]
            if lab.get("abnormal_count", 0) > 0:
                suggestions.append(f"اشرح لي نتائج {lab['test_type']}")

        if meds.data:
            med_name = meds.data[0]["name_ar"]
            suggestions.append(f"هل {med_name} مناسب لحالتي؟")

        suggestions += [
            "ما هو خطر الإصابة بالسكري عندي؟",
            "هل أعراضي مرتبطة بتحاليلي؟",
            "متى أحتاج أجدد أدويتي؟",
        ]
        return {"suggestions": suggestions[:6]}
    except Exception:
        return {
            "suggestions": [
                "ما الذي تغير منذ آخر تحليل؟",
                "هل نتائجي طبيعية؟",
                "ما هي الأدوية التي أتناولها؟",
            ]
        }

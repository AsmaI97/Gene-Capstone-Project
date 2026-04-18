"""
chat_pipeline.py
================
Model 2 — Chat Pipeline Orchestrator

يجمع كل خطوات Model 2 بالترتيب:
1. build_context()         ← context_builder (data_repo + assembler)
2. retrieve()              ← retriever (RAG)
3. ask()                   ← llm_engine (Claude)
4. save_chat_message()     ← يحفظ في Supabase
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.repositories.data_repo                  import get_supabase
from app.services.model2_rag.context_builder     import build_context
from app.services.model2_rag.retriever           import retrieve, index_all_records
from app.services.model2_rag.llm_engine          import ask
from app.models.schemas                          import LLMResponse


# ═══════════════════════════════════════════════════════════
# الدالة الرئيسية
# ═══════════════════════════════════════════════════════════

def run_chat_pipeline(
    user_id:    str,
    question:   str,
    session_id: str | None = None,
) -> dict:
    """
    يشغّل الـ pipeline كاملاً ويرجع الإجابة.
    """

    # ── خطوة 1: جلب البيانات + تجميع الـ timeline ────────
    context = build_context(user_id)
    if not context:
        return {
            "error": "user_not_found",
            "response_text": "لم يتم العثور على بياناتك.",
            "cited_record_ids": [],
            "findings": [],
        }

    if len(context.lab_records) == 0 and len(context.medications) == 0:
        return {
            "error": "insufficient_data",
            "response_text": "تحتاج المحادثة إلى تحليل واحد أو دواء واحد على الأقل.",
            "cited_record_ids": [],
            "findings": [],
        }

    # ── خطوة 2: RAG — البحث في السجلات ───────────────────
    retrieved = retrieve(context, question, top_k=6)

    # ── خطوة 3: Claude يجيب ──────────────────────────────
    response: LLMResponse = ask(context, retrieved, question)

    # ── خطوة 4: حفظ المحادثة ─────────────────────────────
    if not session_id:
        session_id = str(uuid.uuid4())

    _save_message(user_id, session_id, "user", question, [])

    msg_id = _save_message(
        user_id, session_id,
        "assistant",
        response.response_text,
        response.cited_record_ids,
    )

    return {
        "response_text":    response.response_text,
        "cited_record_ids": response.cited_record_ids,
        "findings":         [f.model_dump() for f in response.findings],
        "is_valid":         response.is_valid,
        "rejection_reason": response.rejection_reason,
        "session_id":       session_id,
        "message_id":       msg_id,
    }


# ═══════════════════════════════════════════════════════════
# حفظ رسالة في chat_messages
# ═══════════════════════════════════════════════════════════

def _save_message(
    user_id:          str,
    session_id:       str,
    role:             str,
    text:             str,
    cited_record_ids: list,
) -> str:
    try:
        sb     = get_supabase()
        msg_id = str(uuid.uuid4())

        sb.table("chat_messages").insert({
            "id":               msg_id,
            "user_id":          user_id,
            "session_id":       session_id,
            "role":             role,
            "text":             text,
            "cited_record_ids": cited_record_ids,
            "created_at":       datetime.now(timezone.utc).isoformat(),
        }).execute()

        return msg_id

    except Exception as e:
        print(f"لم يتم حفظ الرسالة: {e}")
        return ""


# ═══════════════════════════════════════════════════════════
# Index Records
# ═══════════════════════════════════════════════════════════

def run_index_pipeline(user_id: str) -> dict:
    """
    يبني embeddings لكل سجلات المستخدم.
    يُستدعى عند إضافة بيانات جديدة.
    """
    context = build_context(user_id)
    if not context:
        return {"error": "user not found"}

    return index_all_records(context)
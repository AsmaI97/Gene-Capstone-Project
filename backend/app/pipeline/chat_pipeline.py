"""
chat_pipeline.py
================
Model 2 — Chat Pipeline Orchestrator

Selective RAG: classify query → route → retrieve only for patient-specific questions.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone

from app.repositories.data_repo import get_supabase
from app.services.model2_rag.context_builder import build_context
from app.services.model2_rag.retriever import retrieve, index_all_records
from app.services.model2_rag.llm_engine import ask
from app.domain.schemas import LLMResponse
from app.services.health_chat.classifier import ChatRoute, classify_query
from app.services.health_chat.messages import (
    pick_emergency_message,
    pick_non_health_refusal,
    pick_insufficient_records_message,
)
from app.services.health_chat.routing_log import log_routing_decision
from app.services.health_chat.response_format import (
    ensure_general_health_voice,
    ensure_emergency_language,
)

logger = logging.getLogger(__name__)


def _rag_min_similarity() -> float:
    try:
        return float(os.environ.get("RAG_MIN_SIMILARITY", "0") or "0")
    except ValueError:
        return 0.0


def _filter_retrieved(retrieved: list[dict], min_sim: float) -> list[dict]:
    if min_sim <= 0:
        return retrieved
    out: list[dict] = []
    for r in retrieved:
        sim = r.get("similarity")
        if sim is None:
            out.append(r)
        elif float(sim) >= min_sim:
            out.append(r)
    return out


def _base_payload(
    *,
    response_text: str,
    cited_record_ids: list,
    findings: list,
    is_valid: bool = True,
    rejection_reason: str | None = None,
    session_id: str,
    message_id: str,
    route: str,
    retrieval_used: bool,
    classifier_source: str,
    response_type: str,
) -> dict:
    out = {
        "response_text": response_text,
        "cited_record_ids": cited_record_ids,
        "findings": findings,
        "is_valid": is_valid,
        "rejection_reason": rejection_reason,
        "session_id": session_id,
        "message_id": message_id,
        "route": route,
        "retrieval_used": retrieval_used,
        "classifier_source": classifier_source,
        "response_type": response_type,
    }
    if os.environ.get("CHAT_ROUTE_DEBUG", "").strip() in ("1", "true", "yes"):
        out["debug"] = {"route": route, "classifier_source": classifier_source}
    return out


def run_chat_pipeline(
    user_id: str,
    question: str,
    session_id: str | None = None,
) -> dict:
    q = (question or "").strip()
    context = build_context(user_id)
    if not context:
        log_routing_decision(
            user_query=q,
            route="user_not_found",
            retrieval_used=False,
            response_type="error",
            classifier_source="n/a",
        )
        return {
            "error": "user_not_found",
            "response_text": "لم يتم العثور على بياناتك.",
            "cited_record_ids": [],
            "findings": [],
        }

    classification = classify_query(q)
    route = classification.route
    src = classification.source

    if not session_id:
        session_id = str(uuid.uuid4())

    has_records = bool(context.lab_records or context.medications)
    retrieval_used = False
    response_type = "pending"

    # ── Emergency: fixed escalation only ─────────────────────
    if route == ChatRoute.emergency_or_high_risk:
        text = ensure_emergency_language(pick_emergency_message(q))
        response_type = "emergency_escalation"
        log_routing_decision(
            user_query=q,
            route=route.value,
            retrieval_used=False,
            response_type=response_type,
            classifier_source=src,
        )
        _save_message(user_id, session_id, "user", q, [])
        msg_id = _save_message(user_id, session_id, "assistant", text, [])
        return _base_payload(
            response_text=text,
            cited_record_ids=[],
            findings=[],
            session_id=session_id,
            message_id=msg_id,
            route=route.value,
            retrieval_used=False,
            classifier_source=src,
            response_type=response_type,
        )

    # ── Non-health: refusal only ──────────────────────────────
    if route == ChatRoute.non_health:
        text = pick_non_health_refusal(q)
        response_type = "non_health_refusal"
        log_routing_decision(
            user_query=q,
            route=route.value,
            retrieval_used=False,
            response_type=response_type,
            classifier_source=src,
        )
        _save_message(user_id, session_id, "user", q, [])
        msg_id = _save_message(user_id, session_id, "assistant", text, [])
        return _base_payload(
            response_text=text,
            cited_record_ids=[],
            findings=[],
            session_id=session_id,
            message_id=msg_id,
            route=route.value,
            retrieval_used=False,
            classifier_source=src,
            response_type=response_type,
        )

    # ── General health: LLM without personal context / RAG ──
    if route == ChatRoute.general_health:
        response_type = "general_health"
        log_routing_decision(
            user_query=q,
            route=route.value,
            retrieval_used=False,
            response_type=response_type,
            classifier_source=src,
        )
        _save_message(user_id, session_id, "user", q, [])
        try:
            llm_resp: LLMResponse = ask(
                context,
                [],
                q,
                answer_mode="general_health",
            )
            llm_resp = ensure_general_health_voice(llm_resp)
        except Exception as exc:
            logger.exception("general_health ask failed: %s", exc)
            llm_resp = LLMResponse(
                response_text="عذراً، حدث خطأ أثناء توليد الإجابة. حاول لاحقاً.",
                cited_record_ids=[],
                findings=[],
                is_valid=False,
                rejection_reason=str(exc),
            )
        msg_id = _save_message(
            user_id,
            session_id,
            "assistant",
            llm_resp.response_text,
            llm_resp.cited_record_ids,
        )
        return _base_payload(
            response_text=llm_resp.response_text,
            cited_record_ids=llm_resp.cited_record_ids,
            findings=[f.model_dump() for f in llm_resp.findings],
            is_valid=llm_resp.is_valid,
            rejection_reason=llm_resp.rejection_reason,
            session_id=session_id,
            message_id=msg_id,
            route=route.value,
            retrieval_used=False,
            classifier_source=src,
            response_type=response_type,
        )

    # ── Patient-specific: RAG when records exist ──────────────
    if route == ChatRoute.patient_specific_health:
        if not has_records:
            text = pick_insufficient_records_message(q)
            response_type = "insufficient_records_for_patient"
            log_routing_decision(
                user_query=q,
                route=route.value,
                retrieval_used=False,
                response_type=response_type,
                classifier_source=src,
            )
            _save_message(user_id, session_id, "user", q, [])
            msg_id = _save_message(user_id, session_id, "assistant", text, [])
            return _base_payload(
                response_text=text,
                cited_record_ids=[],
                findings=[],
                session_id=session_id,
                message_id=msg_id,
                route=route.value,
                retrieval_used=False,
                classifier_source=src,
                response_type=response_type,
            )

        retrieved = retrieve(context, q, top_k=6)
        retrieved = _filter_retrieved(retrieved, _rag_min_similarity())
        retrieval_used = True
        response_type = "patient_rag"
        log_routing_decision(
            user_query=q,
            route=route.value,
            retrieval_used=True,
            response_type=response_type,
            classifier_source=src,
            extra={"retrieved_count": len(retrieved)},
        )
        _save_message(user_id, session_id, "user", q, [])
        try:
            llm_resp = ask(
                context,
                retrieved,
                q,
                answer_mode="patient_specific_health",
            )
        except Exception as exc:
            logger.exception("patient_specific_health ask failed: %s", exc)
            llm_resp = LLMResponse(
                response_text="عذراً، حدث خطأ أثناء توليد الإجابة. حاول لاحقاً.",
                cited_record_ids=[],
                findings=[],
                is_valid=False,
                rejection_reason=str(exc),
            )
        msg_id = _save_message(
            user_id,
            session_id,
            "assistant",
            llm_resp.response_text,
            llm_resp.cited_record_ids,
        )
        return _base_payload(
            response_text=llm_resp.response_text,
            cited_record_ids=llm_resp.cited_record_ids,
            findings=[f.model_dump() for f in llm_resp.findings],
            is_valid=llm_resp.is_valid,
            rejection_reason=llm_resp.rejection_reason,
            session_id=session_id,
            message_id=msg_id,
            route=route.value,
            retrieval_used=retrieval_used,
            classifier_source=src,
            response_type=response_type,
        )

    # Unreachable
    text = pick_non_health_refusal(q)
    _save_message(user_id, session_id, "user", q, [])
    msg_id = _save_message(user_id, session_id, "assistant", text, [])
    return _base_payload(
        response_text=text,
        cited_record_ids=[],
        findings=[],
        session_id=session_id,
        message_id=msg_id,
        route=ChatRoute.non_health.value,
        retrieval_used=False,
        classifier_source="fallback",
        response_type="non_health_refusal",
    )


def _save_message(
    user_id: str,
    session_id: str,
    role: str,
    text: str,
    cited_record_ids: list,
) -> str:
    try:
        sb = get_supabase()
        msg_id = str(uuid.uuid4())

        sb.table("chat_messages").insert(
            {
                "id": msg_id,
                "user_id": user_id,
                "session_id": session_id,
                "role": role,
                "text": text,
                "cited_record_ids": cited_record_ids,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        ).execute()

        return msg_id

    except Exception as e:
        print(f"لم يتم حفظ الرسالة: {e}")
        return ""


def run_index_pipeline(user_id: str) -> dict:
    """Build embeddings for all user records (unchanged)."""
    context = build_context(user_id)
    if not context:
        return {"error": "user not found"}

    return index_all_records(context)

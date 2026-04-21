"""
llm_engine.py
=============
Model 2 — Conversational LLM (OpenAI Chat Completions, JSON mode).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from openai import OpenAI

from app.domain.schemas import (
    PatientContext,
    Finding,
    FindingType,
    Severity,
    LLMResponse,
)
from app.services.model2_rag.output_validator import validate_chat_response

AnswerMode = Literal["general_health", "patient_specific_health"]


def _client() -> OpenAI:
    """
    Chat completions must not reuse OPENAI_BASE_URL (often Groq for VLM).
    Use OPENAI_CHAT_BASE_URL or the public OpenAI API host only.
    """
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY is not set")
    base = os.environ.get("OPENAI_CHAT_BASE_URL") or "https://api.openai.com/v1"
    return OpenAI(api_key=key, base_url=base)


def _chat_model() -> str:
    return os.environ.get("OPENAI_CHAT_MODEL", "gpt-4o")


_PROMPT_DIR = Path(__file__).parent.parent.parent / "prompts"
_SYSTEM_PATIENT = (_PROMPT_DIR / "chat_prompt.txt").read_text(encoding="utf-8")
_SYSTEM_GENERAL = (_PROMPT_DIR / "chat_prompt_general.txt").read_text(encoding="utf-8")


def ask(
    context: PatientContext,
    retrieved: list[dict],
    question: str,
    *,
    answer_mode: AnswerMode = "patient_specific_health",
    max_retries: int = 3,
) -> LLMResponse:
    """
    Build prompt, call OpenAI, validate, retry up to max_retries.
    For general_health, personal context is not sent — only the question.
    """
    system = _SYSTEM_GENERAL if answer_mode == "general_health" else _SYSTEM_PATIENT
    user_prompt = (
        _build_user_prompt_general(question)
        if answer_mode == "general_health"
        else _build_user_prompt(context, retrieved, question)
    )
    require_citations = answer_mode == "patient_specific_health"
    try:
        client = _client()
        model = _chat_model()
    except Exception as e:
        print(f"LLM client init failed: {e}")
        return LLMResponse(
            response_text=(
                "عذراً، خدمة الدردشة غير مهيأة (تحقق من OPENAI_API_KEY وOPENAI_CHAT_BASE_URL)."
            ),
            cited_record_ids=[],
            findings=[],
            is_valid=False,
            retry_count=0,
            rejection_reason=str(e),
        )

    for attempt in range(max_retries):
        try:
            
            response = client.chat.completions.create(
                model=model,
                max_tokens=1500,
                temperature=0.2,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_prompt},
                ],
            )
            raw_text = (response.choices[0].message.content or "").strip()
            result = _parse_response(raw_text)
            is_valid, reason = validate_chat_response(
                result,
                context,
                require_record_citations=require_citations,
            )
            
            if is_valid:
                result.is_valid = True
                result.retry_count = attempt
                return result
            result.rejection_reason = reason
        except Exception as e:
            print(f"LLM attempt {attempt + 1} failed: {e}")
            continue

    return LLMResponse(
        response_text="عذراً، لم أتمكن من معالجة سؤالك. حاول مرة أخرى.",
        cited_record_ids=[],
        findings=[],
        is_valid=False,
        retry_count=max_retries,
        rejection_reason="فشلت كل المحاولات",
    )


def _build_user_prompt_general(question: str) -> str:
    return (
        "السؤال (معلومات صحية عامة فقط — لا تستخدم أي سجلات شخصية؛ لم تطلع على بيانات المستخدم):\n"
        f"{question.strip()}"
    )


def _build_user_prompt(
    context: PatientContext,
    retrieved: list[dict],
    question: str,
) -> str:
    parts = []

    parts.append("معلومات المريض:")
    parts.append(
        f"  الاسم: {context.user.name} · العمر: {context.user.age} · الجنس: "
        f"{'ذكر' if context.user.gender == 'male' else 'أنثى'}"
    )
    parts.append("")

    if retrieved:
        parts.append("السجلات ذات الصلة بالسؤال (مسترجعة بالـ RAG):")
        for rec in retrieved:
            sim = rec.get("similarity")
            sim_note = f" (similarity={sim:.3f})" if isinstance(sim, (int, float)) else ""
            parts.append(
                f"  [ID:{rec['record_id']}] [{rec['record_type'].upper()}] "
                f"{rec['content']}{sim_note}"
            )
        parts.append("")

    if context.parameter_series:
        parts.append("الأنماط المحسوبة من السجلات:")
        for series in context.parameter_series:
            parts.append(f"  {series.parameter_name}: {series.trend_summary_ar}")
            if series.record_ids:
                parts.append(f"    IDs: {', '.join(series.record_ids)}")
        parts.append("")

    parts.append("السياق الزمني (آخر الأحداث):")
    timeline_filtered = [e for e in context.timeline if str(e.date) != "1900-01-01"][-8:]
    for event in timeline_filtered:
        parts.append(
            f"  [{event.date}] [ID:{event.id}] {event.type.value.upper()} — {event.title}"
        )

    family_events = [e for e in context.timeline if str(e.date) == "1900-01-01"]
    if family_events:
        parts.append("")
        parts.append("التاريخ العائلي:")
        for e in family_events:
            parts.append(f"  [ID:{e.id}] {e.summary}")
    parts.append("")

    parts.append("IDs المتاحة للاستشهاد:")
    parts.append(f"  Records:    {[r.id for r in context.lab_records]}")
    parts.append(f"  Medications:{[m.id for m in context.medications]}")
    parts.append(f"  Family:     {[f.id for f in context.family_conditions]}")
    parts.append("")

    parts.append(f"سؤال المريض: {question}")

    return "\n".join(parts)


def _parse_response(raw_text: str) -> LLMResponse:
    try:
        clean = raw_text.strip()
        if clean.startswith("```"):
            lines = clean.split("\n")
            clean = "\n".join(lines[1:-1])

        data = json.loads(clean)

        findings = []
        for item in data.get("findings", []) or []:
            try:
                findings.append(
                    Finding(
                        type=FindingType(item.get("type", "trend")),
                        summary_ar=item.get("summary_ar", ""),
                        severity=Severity(item.get("severity", "info")),
                        evidence_record_ids=item.get("evidence_record_ids", []),
                        evidence_med_ids=item.get("evidence_medication_ids", []),
                        evidence_family_ids=item.get("evidence_family_ids", []),
                        evidence_symptom_ids=item.get("evidence_symptom_ids", []),
                        evidence_insight_ids=item.get("evidence_insight_ids", []),
                        temporal_span=item.get("temporal_span"),
                    )
                )
            except Exception:
                continue

        rec_ids = list(dict.fromkeys(data.get("cited_record_ids", []) or []))
        med_ids = list(dict.fromkeys(data.get("cited_medication_ids", []) or []))
        sym_ids = list(dict.fromkeys(data.get("cited_symptom_ids", []) or []))
        fam_ids = list(dict.fromkeys(data.get("cited_family_ids", []) or []))
        ins_ids = list(dict.fromkeys(data.get("cited_insight_ids", []) or []))
        return LLMResponse(
            response_text=data.get("response_text", ""),
            cited_record_ids=rec_ids,
            cited_medication_ids=med_ids,
            cited_symptom_ids=sym_ids,
            cited_family_ids=fam_ids,
            cited_insight_ids=ins_ids,
            findings=findings,
            is_valid=False,
        )

    except Exception:
        return LLMResponse(
            response_text=raw_text,
            cited_record_ids=[],
            findings=[],
            is_valid=False,
            rejection_reason="فشل تحليل JSON",
        )
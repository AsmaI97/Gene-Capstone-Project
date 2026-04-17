"""
llm_engine.py
=============
Model 2 — Conversational LLM

يأخذ:
- PatientContext (مجمّع من assembler)
- retrieved_records (من retriever)
- question (سؤال المستخدم)

يرجع: LLMResponse
"""

import json
import os
from pathlib import Path

from anthropic import Anthropic
from app.models.schemas import (
    PatientContext,
    Finding,
    FindingType,
    Severity,
    LLMResponse,
)
from app.services.model2_rag.output_validator import validate_chat_response

# ── Claude Client ─────────────────────────────────────────
client = Anthropic(api_key=os.environ["CLAUDE_API_KEY"])
MODEL  = "claude-sonnet-4-6"

# ── System Prompt ─────────────────────────────────────────
PROMPT_PATH   = Path(__file__).parent.parent.parent / "prompts" / "chat_prompt.txt"
SYSTEM_PROMPT = PROMPT_PATH.read_text(encoding="utf-8")


# ═══════════════════════════════════════════════════════════
# الدالة الرئيسية
# ═══════════════════════════════════════════════════════════

def ask(
    context: PatientContext,
    retrieved: list[dict],
    question: str,
    max_retries: int = 3,
) -> LLMResponse:
    """
    يبني الـ prompt ويرسل لـ Claude ويرجع LLMResponse.
    يعيد المحاولة لو فشل التحقق (max 3 مرات).
    """
    user_prompt = _build_user_prompt(context, retrieved, question)

    for attempt in range(max_retries):
        try:
            response = client.messages.create(
                model=MODEL,
                max_tokens=1500,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            )

            raw_text = response.content[0].text.strip()
            result   = _parse_response(raw_text)

            is_valid, reason = validate_chat_response(result, context)
            if is_valid:
                result.is_valid    = True
                result.retry_count = attempt
                return result
            result.rejection_reason = reason

        except Exception as e:
            print(f"LLM attempt {attempt + 1} failed: {e}")
            continue

    # لو فشلت كل المحاولات
    return LLMResponse(
        response_text="عذراً، لم أتمكن من معالجة سؤالك. حاول مرة أخرى.",
        cited_record_ids=[],
        findings=[],
        is_valid=False,
        retry_count=max_retries,
        rejection_reason="فشلت كل المحاولات",
    )


# ═══════════════════════════════════════════════════════════
# بناء الـ User Prompt
# ═══════════════════════════════════════════════════════════

def _build_user_prompt(
    context: PatientContext,
    retrieved: list[dict],
    question: str,
) -> str:
    parts = []

    # ── معلومات المريض ────────────────────────────────────
    parts.append("معلومات المريض:")
    parts.append(f"  الاسم: {context.user.name} · العمر: {context.user.age} · الجنس: {'ذكر' if context.user.gender == 'male' else 'أنثى'}")
    parts.append("")

    # ── السجلات المسترجعة من RAG ──────────────────────────
    if retrieved:
        parts.append("السجلات ذات الصلة بالسؤال (مسترجعة بالـ RAG):")
        for rec in retrieved:
            parts.append(f"  [ID:{rec['record_id']}] [{rec['record_type'].upper()}] {rec['content']}")
        parts.append("")

    # ── الأنماط المحسوبة ──────────────────────────────────
    if context.parameter_series:
        parts.append("الأنماط المحسوبة من السجلات:")
        for series in context.parameter_series:
            parts.append(f"  {series.parameter_name}: {series.trend_summary_ar}")
            # أضف IDs المقابلة
            if series.record_ids:
                parts.append(f"    IDs: {', '.join(series.record_ids)}")
        parts.append("")

    # ── السياق الزمني المختصر ─────────────────────────────
    parts.append("السياق الزمني (آخر الأحداث):")
    timeline_filtered = [
        e for e in context.timeline
        if str(e.date) != "1900-01-01"
    ][-8:]  # آخر 8 أحداث فقط

    for event in timeline_filtered:
        parts.append(f"  [{event.date}] [ID:{event.id}] {event.type.value.upper()} — {event.title}")

    # التاريخ العائلي
    family_events = [e for e in context.timeline if str(e.date) == "1900-01-01"]
    if family_events:
        parts.append("")
        parts.append("التاريخ العائلي:")
        for e in family_events:
            parts.append(f"  [ID:{e.id}] {e.summary}")
    parts.append("")

    # ── IDs المتاحة للاستشهاد ─────────────────────────────
    parts.append("IDs المتاحة للاستشهاد:")
    parts.append(f"  Records:    {[r.id for r in context.lab_records]}")
    parts.append(f"  Medications:{[m.id for m in context.medications]}")
    parts.append(f"  Family:     {[f.id for f in context.family_conditions]}")
    parts.append("")

    # ── السؤال ────────────────────────────────────────────
    parts.append(f"سؤال المريض: {question}")

    return "\n".join(parts)


# ═══════════════════════════════════════════════════════════
# تحليل الـ JSON المُرجَع من Claude
# ═══════════════════════════════════════════════════════════

def _parse_response(raw_text: str) -> LLMResponse:
    """
    يحول نص JSON لـ LLMResponse.
    يتعامل مع markdown code blocks لو Claude أضافها.
    """
    try:
        clean = raw_text.strip()
        if clean.startswith("```"):
            lines = clean.split("\n")
            clean = "\n".join(lines[1:-1])

        data = json.loads(clean)

        # تحويل findings
        findings = []
        for item in data.get("findings", []):
            try:
                findings.append(Finding(
                    type=FindingType(item.get("type", "trend")),
                    summary_ar=item.get("summary_ar", ""),
                    severity=Severity(item.get("severity", "info")),
                    evidence_record_ids=item.get("evidence_record_ids", []),
                    evidence_med_ids=item.get("evidence_medication_ids", []),
                    evidence_family_ids=item.get("evidence_family_ids", []),
                    temporal_span=item.get("temporal_span"),
                ))
            except Exception:
                continue

        cited_any = list(dict.fromkeys(
            (data.get("cited_record_ids", []) or [])
            + (data.get("cited_medication_ids", []) or [])
            + (data.get("cited_family_ids", []) or [])
            + (data.get("cited_symptom_ids", []) or [])
            + (data.get("cited_insight_ids", []) or [])
        ))
        return LLMResponse(
            response_text=data.get("response_text", ""),
            cited_record_ids=cited_any,
            findings=findings,
            is_valid=False,
        )

    except Exception:
        # لو فشل التحليل — نرجع النص كـ response_text مباشرة
        return LLMResponse(
            response_text=raw_text,
            cited_record_ids=[],
            findings=[],
            is_valid=False,
            rejection_reason="فشل تحليل JSON",
        )
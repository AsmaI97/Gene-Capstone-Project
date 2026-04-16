"""
reasoning_engine.py
===================
Model 3 — Insight Engine
يأخذ PatientContext مكتملاً (بعد الـ assembler)
ويبني prompt ويرسله لـ Claude
ويرجع قائمة من Finding objects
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
)

# ── إعداد Claude ──────────────────────────────────────────
client = Anthropic(api_key=os.environ["CLAUDE_API_KEY"])
MODEL  = "claude-sonnet-4-6"

# ── قراءة الـ prompt الثابت من الملف ─────────────────────
PROMPT_PATH = Path(__file__).parent.parent.parent / "prompts" / "insight_prompt.txt"
SYSTEM_PROMPT = PROMPT_PATH.read_text(encoding="utf-8")


# ─────────────────────────────────────────────────────────
# الدالة الرئيسية
# ─────────────────────────────────────────────────────────

def run_insight_reasoning(context: PatientContext) -> list[Finding]:
    """
    يأخذ PatientContext مكتملاً ويرجع قائمة findings.
    لا يتحقق من الـ output هنا — هذا دور validator.py
    """
    user_prompt = _build_user_prompt(context)

    response = client.messages.create(
        model=MODEL,
        max_tokens=2000,
        system=SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": user_prompt}
        ],
    )

    raw_text = response.content[0].text.strip()
    return _parse_findings(raw_text)


# ─────────────────────────────────────────────────────────
# بناء الـ User Prompt
# ─────────────────────────────────────────────────────────


def _build_user_prompt(context: PatientContext) -> str:
    parts = []
 
    # ── معلومات المريض ────────────────────────────────────
    parts.append("معلومات المريض:")
    parts.append(f"  الاسم: {context.user.name}")
    parts.append(f"  العمر: {context.user.age} سنة")
    parts.append(f"  الجنس: {'ذكر' if context.user.gender == 'male' else 'أنثى'}")
    parts.append("")
 
    # ── IDs المتاحة — مهم جداً ───────────────────────────
    # Claude يجب أن يستخدم هذه الـ IDs فقط في evidence
    parts.append("═══ IDs المتاحة للاستشهاد ═══")
    parts.append("RECORD IDs (استخدمها في evidence_record_ids):")
    for rec in context.lab_records:
        parts.append(f"  {rec.id} ← {rec.test_type} بتاريخ {rec.test_date}")
    parts.append("")
 
    parts.append("MEDICATION IDs (استخدمها في evidence_medication_ids):")
    for med in context.medications:
        parts.append(f"  {med.id} ← {med.name_ar} {med.dose} بدأ {med.start_date}")
    parts.append("")
 
    parts.append("FAMILY IDs (استخدمها في evidence_family_ids):")
    for fam in context.family_conditions:
        parts.append(f"  {fam.id} ← {fam.member.ar} — {fam.condition_ar}")
    parts.append("═══════════════════════════════")
    parts.append("")
 
    # ── السياق الزمني الكامل ──────────────────────────────
    parts.append("السياق الزمني (مرتب من الأقدم للأحدث):")
    for event in context.timeline:
        date_str = str(event.date) if str(event.date) != "1900-01-01" else "التاريخ العائلي"
        abnormal = " ⚠️" if event.has_abnormal else ""
        # نضيف الـ ID في السياق الزمني
        id_hint = f" [ID:{event.id}]" if event.id else ""
        parts.append(f"  [{date_str}]{id_hint} {event.type.value.upper()} — {event.title}{abnormal}")
        if event.summary:
            parts.append(f"    {event.summary}")
    parts.append("")
 
    # ── الأنماط المحسوبة مسبقاً ───────────────────────────
    if context.parameter_series:
        parts.append("الأنماط المحسوبة (time-series):")
        for series in context.parameter_series:
            parts.append(f"  {series.parameter_name}: {series.trend_summary_ar}")
            parts.append(f"    الاتجاه: {series.trend.value}")
            parts.append(f"    دائماً غير طبيعي: {'نعم' if series.consistently_abnormal else 'لا'}")
            # نضيف الـ IDs المقابلة للقيم
            points_with_values = [p for p in series.points if p.value is not None]
            if points_with_values:
                vals = " → ".join(
                    f"{p.value} [ID:{p.record_id}] ({p.date})"
                    for p in points_with_values
                )
                parts.append(f"    القيم: {vals}")
        parts.append("")
 
    # ── الأدوية النشطة ────────────────────────────────────
    active_meds = [m for m in context.medications if m.end_date is None]
    if active_meds:
        parts.append("الأدوية النشطة حالياً:")
        for med in active_meds:
            parts.append(f"  [ID:{med.id}] {med.name_ar} {med.dose} — بدأ {med.start_date}")
            if med.reason:
                parts.append(f"    السبب: {med.reason}")
        parts.append("")
 
    # ── التاريخ العائلي ───────────────────────────────────
    if context.family_conditions:
        parts.append("التاريخ العائلي:")
        for fam in context.family_conditions:
            msg = fam.age_gap_message(context.user.age)
            line = msg or f"{fam.member.ar} — {fam.condition_ar}"
            parts.append(f"  [ID:{fam.id}] {line}")
        parts.append("")
 
    # ── الـ insights السابقة ──────────────────────────────
    if context.previous_insights:
        parts.append("الـ insights المكتشفة مسبقاً (لا تكررها):")
        for ins in context.previous_insights:
            parts.append(f"  [{ins.type.value}] {ins.summary_ar}")
        parts.append("")
 
    parts.append(
        "مهم جداً: في كل finding، استخدم فقط الـ IDs الموجودة في قائمة IDs المتاحة أعلاه.\n"
        "لا تستخدم التواريخ كـ IDs — استخدم فقط القيم التي تبدأ بـ rec_ أو med_ أو fam_\n"
        "بناءً على كل ما سبق، اكتشف الأنماط الجديدة وأرجع JSON فقط."
    )
 
    return "\n".join(parts)


# ─────────────────────────────────────────────────────────
# تحليل الـ JSON المُرجَع من Claude
# ─────────────────────────────────────────────────────────

def _parse_findings(raw_text: str) -> list[Finding]:
    """
    يحول نص JSON لقائمة Finding objects.
    لو فشل التحليل يرجع قائمة فارغة.
    """
    try:
        # نظّف أي markdown لو Claude أضافه
        clean = raw_text.strip()
        if clean.startswith("```"):
            lines = clean.split("\n")
            clean = "\n".join(lines[1:-1])

        data = json.loads(clean)

        if not isinstance(data, list):
            return []

        findings = []
        for item in data:
            try:
                finding = Finding(
                    type=FindingType(item.get("type", "trend")),
                    summary_ar=item.get("text_ar", ""),
                    severity=Severity(item.get("severity", "info")),
                    evidence_record_ids=item.get("evidence_record_ids", []),
                    evidence_med_ids=item.get("evidence_medication_ids", []),
                    evidence_family_ids=item.get("evidence_family_ids", []),
                    temporal_span=item.get("temporal_span"),
                )
                findings.append(finding)
            except Exception:
                # لو finding واحد فيه خطأ، نتجاهله ونكمل
                continue

        return findings

    except Exception:
        return []
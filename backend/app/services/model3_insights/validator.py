"""
validator.py
============
Model 3 — Insight Validator
يتحقق من كل finding قبل حفظه في قاعدة البيانات.

4 تحققات:
1. هل فيه evidence من أي نوع؟
2. هل الـ record_ids موجودة فعلاً في DB؟
3. هل الـ trend direction صحيح؟
4. هل فيه لغة تشخيصية؟
"""

from __future__ import annotations

import re
from app.domain.schemas import Finding, PatientContext, TrendDirection

# ── كلمات تشخيصية ممنوعة ──────────────────────────────────
DIAGNOSTIC_PHRASES = [
    "عندك",
    "أنت مصاب",
    "تعاني من",
    "مريض بـ",
    "أُصبت بـ",
    "تم تشخيصك بـ",
    "you have",
    "you are diagnosed",
    "you suffer from",
]


# ─────────────────────────────────────────────────────────
# الدالة الرئيسية
# ─────────────────────────────────────────────────────────

def validate_findings(
    findings: list[Finding],
    context: PatientContext,
) -> tuple[list[Finding], list[dict]]:
    """
    يرجع:
    - valid_findings: الـ findings التي اجتازت كل التحققات
    - rejected: قائمة الـ findings المرفوضة مع سبب الرفض
    """
    valid = []
    rejected = []

    # جمّع كل الـ IDs الموجودة فعلاً في الـ context
    all_record_ids = {rec.id for rec in context.lab_records}
    all_med_ids    = {med.id for med in context.medications}
    all_family_ids = {fam.id for fam in context.family_conditions}

    # خريطة الـ trends المحسوبة مسبقاً
    computed_trends = {
        s.parameter_name: s.trend
        for s in context.parameter_series
    }

    for finding in findings:
        reason = _check_finding(
            finding,
            all_record_ids,
            all_med_ids,
            all_family_ids,
            computed_trends,
        )
        if reason:
            rejected.append({"finding": finding.summary_ar, "reason": reason})
        else:
            valid.append(finding)

    return valid, rejected


# ─────────────────────────────────────────────────────────
# تحقق من finding واحد
# ─────────────────────────────────────────────────────────

def _check_finding(
    finding: Finding,
    all_record_ids: set,
    all_med_ids: set,
    all_family_ids: set,
    computed_trends: dict,
) -> str | None:
    """
    يرجع سبب الرفض كـ string، أو None لو الـ finding صحيح.
    """

    # ── تحقق 1: هل فيه evidence؟ ─────────────────────────
    if not finding.has_evidence:
        return "لا يوجد evidence — finding بدون مصدر"

    # ── تحقق 2: هل الـ record_ids موجودة في DB؟ ──────────
    for rid in finding.evidence_record_ids:
        if rid not in all_record_ids:
            return f"record_id غير موجود في قاعدة البيانات: {rid}"

    for mid in finding.evidence_med_ids:
        if mid not in all_med_ids:
            return f"medication_id غير موجود: {mid}"

    for fid in finding.evidence_family_ids:
        if fid not in all_family_ids:
            return f"family_id غير موجود: {fid}"

    # ── تحقق 3: هل الـ trend direction صحيح؟ ────────────
    if finding.type.value == "trend":
        trend_check = _verify_trend_direction(finding, computed_trends)
        if trend_check:
            return trend_check

    # ── تحقق 4: هل فيه لغة تشخيصية؟ ─────────────────────
    text = finding.summary_ar.lower()
    for phrase in DIAGNOSTIC_PHRASES:
        if phrase.lower() in text:
            return f"لغة تشخيصية ممنوعة: '{phrase}'"

    return None  # ✓ Finding صحيح


# ─────────────────────────────────────────────────────────
# التحقق من اتجاه الـ trend
# ─────────────────────────────────────────────────────────

def _verify_trend_direction(
    finding: Finding,
    computed_trends: dict,
) -> str | None:
    """
    يتحقق أن الـ trend المذكور في النص يتطابق مع
    الـ trend المحسوب مسبقاً في assembler.py
    """
    text = finding.summary_ar

    # ابحث عن كلمات تدل على ارتفاع أو انخفاض في النص
    mentions_rising  = any(w in text for w in ["ارتفاع", "يرتفع", "تصاعد", "زيادة"])
    mentions_falling = any(w in text for w in ["انخفاض", "ينخفض", "تنازل", "نقص"])

    if not mentions_rising and not mentions_falling:
        return None  # لا يمكن التحقق — نقبله

    # ابحث في الـ computed_trends عن أي parameter مذكور في النص
    for param_name, trend in computed_trends.items():
        param_ar = param_name  # مبسط — في الإنتاج نستخدم lookup أكبر
        if param_ar not in text and param_name not in text:
            continue

        if mentions_rising and trend == TrendDirection.falling:
            return f"تعارض: النص يقول ارتفاع لكن {param_name} في انخفاض فعلي"

        if mentions_falling and trend == TrendDirection.rising:
            return f"تعارض: النص يقول انخفاض لكن {param_name} في ارتفاع فعلي"

    return None
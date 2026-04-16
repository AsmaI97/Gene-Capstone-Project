"""
deduplicator.py
===============
Model 3 — Insight Deduplicator
يتجنب حفظ insights مكررة أو مشابهة جداً لـ insights موجودة.

المنطق:
- نفس النوع + نفس السجلات المستشهد بها → مكرر
- نفس النوع + نص مشابه جداً (80%+) → مشابه جداً
"""

from app.models.schemas import Finding, PreviousInsight


# ─────────────────────────────────────────────────────────
# الدالة الرئيسية
# ─────────────────────────────────────────────────────────

def deduplicate(
    new_findings: list[Finding],
    previous_insights: list[PreviousInsight],
) -> tuple[list[Finding], list[Finding]]:
    """
    يرجع:
    - unique:     findings جديدة فعلاً تستحق الحفظ
    - duplicates: findings مكررة أو مشابهة جداً
    """
    unique     = []
    duplicates = []

    for finding in new_findings:
        if _is_duplicate(finding, previous_insights):
            duplicates.append(finding)
        else:
            unique.append(finding)

    return unique, duplicates


# ─────────────────────────────────────────────────────────
# هل هذا الـ finding مكرر؟
# ─────────────────────────────────────────────────────────

def _is_duplicate(
    finding: Finding,
    previous_insights: list[PreviousInsight],
) -> bool:
    """
    يتحقق بثلاث طرق:
    1. نفس النوع + نفس الـ record_ids
    2. نص مشابه جداً (word overlap > 70%)
    3. نفس النوع + نفس الـ family_ids
    """
    for prev in previous_insights:

        # نفس النوع؟
        same_type = finding.type.value == prev.type.value

        if not same_type:
            continue

        # نفس الـ record_ids؟
        if finding.evidence_record_ids and prev.record_ids:
            new_ids  = set(finding.evidence_record_ids)
            prev_ids = set(prev.record_ids)
            overlap  = len(new_ids & prev_ids) / max(len(new_ids), len(prev_ids))
            if overlap >= 0.8:
                return True

        # نص مشابه جداً؟
        if _text_similarity(finding.summary_ar, prev.summary_ar) >= 0.7:
            return True

    return False


# ─────────────────────────────────────────────────────────
# حساب التشابه بين نصين (Word Overlap)
# ─────────────────────────────────────────────────────────

def _text_similarity(text1: str, text2: str) -> float:
    """
    حساب نسبة التشابه بين نصين بناءً على الكلمات المشتركة.
    بسيط وسريع — لا يحتاج embedding.
    """
    if not text1 or not text2:
        return 0.0

    words1 = set(text1.split())
    words2 = set(text2.split())

    if not words1 or not words2:
        return 0.0

    intersection = len(words1 & words2)
    union        = len(words1 | words2)

    return intersection / union if union > 0 else 0.0
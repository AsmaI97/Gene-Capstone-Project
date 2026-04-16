"""
insights_pipeline.py
====================
🔥 Model 3 Orchestrator
يجمع كل خطوات الـ Insight Engine بالترتيب:

1. get_patient_context()   ← data_repo.py
2. assemble()              ← assembler.py
3. run_insight_reasoning() ← reasoning_engine.py
4. validate_findings()     ← validator.py
5. deduplicate()           ← deduplicator.py
6. save_insights()         ← يحفظ في Supabase

يُستدعى:
- عند رفع تحليل جديد (trigger)
- من cron job يومي
"""

import uuid
from datetime import datetime, timezone

from app.repositories.data_repo     import get_patient_context, get_supabase
from app.services.model2_rag.assembler import assemble
from app.services.model3_insights.reasoning_engine import run_insight_reasoning
from app.services.model3_insights.validator         import validate_findings
from app.services.model3_insights.deduplicator      import deduplicate
from app.models.schemas import Finding


# ─────────────────────────────────────────────────────────
# الدالة الرئيسية
# ─────────────────────────────────────────────────────────

def run_insights_pipeline(user_id: str) -> dict:
    """
    يشغّل الـ pipeline كاملاً لمستخدم واحد.
    يرجع ملخصاً بما حدث.
    """

    # ── خطوة 1: جلب البيانات ─────────────────────────────
    context = get_patient_context(user_id)
    if not context:
        return {"error": "user not found", "saved": 0}

    # ── خطوة 2: تجميع الـ timeline ───────────────────────
    context = assemble(context)

    # ── خطوة 3: LLM Reasoning ────────────────────────────
    raw_findings = run_insight_reasoning(context)

    if not raw_findings:
        return {
            "user_id": user_id,
            "raw":     0,
            "valid":   0,
            "unique":  0,
            "saved":   0,
            "message": "لم يكتشف الـ LLM أي أنماط جديدة",
        }

    # ── خطوة 4: Validation ───────────────────────────────
    valid_findings, rejected = validate_findings(raw_findings, context)

    # ── خطوة 5: Deduplication ────────────────────────────
    unique_findings, duplicates = deduplicate(
        valid_findings,
        context.previous_insights,
    )

    # ── خطوة 6: حفظ في Supabase ──────────────────────────
    saved_count = _save_insights(user_id, unique_findings)

    return {
        "user_id":   user_id,
        "raw":       len(raw_findings),
        "valid":     len(valid_findings),
        "rejected":  len(rejected),
        "unique":    len(unique_findings),
        "duplicate": len(duplicates),
        "saved":     saved_count,
    }


# ─────────────────────────────────────────────────────────
# حفظ الـ Insights في Supabase
# ─────────────────────────────────────────────────────────

def _save_insights(user_id: str, findings: list[Finding]) -> int:
    """
    يحفظ كل finding في جدول insights.
    يرجع عدد ما تم حفظه.
    """
    if not findings:
        return 0

    sb = get_supabase()
    saved = 0

    for finding in findings:
        try:
            insight_id = f"ins_{uuid.uuid4().hex[:12]}"

            sb.table("insights").insert({
                "id":                   insight_id,
                "user_id":              user_id,
                "type":                 finding.type.value,
                "summary_ar":           finding.summary_ar,
                "severity":             finding.severity.value,
                "evidence_record_ids":  finding.evidence_record_ids,
                "evidence_med_ids":     finding.evidence_med_ids,
                "evidence_family_ids":  finding.evidence_family_ids,
                "is_dismissed":         False,
                "created_at":           datetime.now(timezone.utc).isoformat(),
            }).execute()

            saved += 1

        except Exception as e:
            # لو فشل حفظ insight واحد، نكمل للباقي
            print(f"فشل حفظ insight: {e}")
            continue

    return saved
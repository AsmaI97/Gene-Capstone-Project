"""
insights_pipeline.py
====================
 Model 3 Orchestrator

1. get_patient_context()   ← data_repo.py
2. assemble()              ← assembler.py
3. run_insight_reasoning() ← reasoning_engine.py
4. validate_findings()     ← validator.py
5. deduplicate()           ← deduplicator.py
6. save_insights()         ←  Supabase

يُستدعى:
- عند رفع تحليل جديد (trigger)
- من cron job يومي
"""

from __future__ import annotations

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

def run_insights_pipeline(user_id: str, triggered_by: str = "manual") -> dict:
    """
    يشغّل الـ pipeline كاملاً لمستخدم واحد.
    يرجع ملخصاً بما حدث.
    """

    # ── خطوة 1: جلب البيانات ─────────────────────────────
    context = get_patient_context(user_id)
    if not context:
        return {"error": "user not found", "saved": 0}

    if not _meets_longitudinal_precondition(context):
        return {
            "error": "insufficient_longitudinal_data",
            "user_id": user_id,
            "saved": 0,
            "message": "Requires 2+ lab reports or medication+lab combination",
            "triggered_by": triggered_by,
        }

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
        "triggered_by": triggered_by,
    }


def run_insights_for_all_users(max_users: int | None = None, triggered_by: str = "nightly_scheduler") -> dict:
    """
    Executes insights pipeline for all users (used by background scheduler).
    """
    sb = get_supabase()
    query = sb.table("users").select("id")
    if max_users:
        query = query.limit(max_users)
    users_res = query.execute()
    user_ids = [u["id"] for u in (users_res.data or []) if u.get("id")]

    ran = 0
    saved_total = 0
    skipped = 0
    failed = 0

    for uid in user_ids:
        try:
            result = run_insights_pipeline(uid, triggered_by=triggered_by)
            if result.get("error") == "insufficient_longitudinal_data":
                skipped += 1
                continue
            if result.get("error"):
                failed += 1
                continue
            ran += 1
            saved_total += int(result.get("saved", 0))
        except Exception:
            failed += 1

    return {
        "users_total": len(user_ids),
        "ran": ran,
        "skipped": skipped,
        "failed": failed,
        "saved_total": saved_total,
        "triggered_by": triggered_by,
    }


def _meets_longitudinal_precondition(context) -> bool:
    labs_count = len(context.lab_records)
    meds_count = len(context.medications)
    return labs_count >= 2 or (labs_count >= 1 and meds_count >= 1)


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
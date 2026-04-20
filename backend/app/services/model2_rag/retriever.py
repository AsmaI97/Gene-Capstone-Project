"""
retriever.py
============
Model 2 — RAG Retrieval

3 دوال رئيسية:
1. embed_text(text)              ← يحول نص لـ vector
2. index_all_records(context)    ← يحفظ embeddings لكل سجلات المستخدم
3. retrieve(context, question)   ← يبحث ويرجع أقرب السجلات
"""

import os
import uuid
from datetime import datetime, timezone
from typing import Optional

from openai import OpenAI
from app.domain.schemas import PatientContext
from app.repositories.data_repo import get_supabase

# ── OpenAI Client (lazy; embeddings use OpenAI-compatible host, not VLM Groq URL) ──
_embed_client: Optional[OpenAI] = None
EMBED_MODEL = "text-embedding-3-small"
EMBED_DIM = 1536


def _embedding_client() -> OpenAI:
    global _embed_client
    if _embed_client is None:
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        base = os.environ.get("OPENAI_EMBED_BASE_URL") or "https://api.openai.com/v1"
        _embed_client = OpenAI(api_key=key, base_url=base)
    return _embed_client


# ═══════════════════════════════════════════════════════════
# 1 — Embed Text
# ═══════════════════════════════════════════════════════════

def embed_text(text: str) -> list[float]:
    """
    يحول نص لـ vector بـ 1536 رقم.
    يُستخدم لتحويل السجلات والأسئلة.
    """
    response = _embedding_client().embeddings.create(
        model=EMBED_MODEL,
        input=text,
    )
    return response.data[0].embedding


# ═══════════════════════════════════════════════════════════
# 2 — Index All Records
# ═══════════════════════════════════════════════════════════

def index_all_records(context: PatientContext) -> dict:
    """
    يحول كل سجلات المستخدم لـ embeddings ويحفظها في Supabase.
    يُستدعى عند:
    - رفع تحليل جديد
    - إضافة دواء أو عرض أو تاريخ عائلي
    """
    sb = get_supabase()
    saved = 0
    errors = 0

    # ── احذف الـ embeddings القديمة أولاً ─────────────────
    sb.table("record_embeddings") \
      .delete() \
      .eq("user_id", context.user.id) \
      .execute()

    records_to_index = []

    # ── Lab Records ────────────────────────────────────────
    for rec in context.lab_records:
        results_text = " · ".join(
            f"{r.parameter_name_ar or r.parameter_name}={r.value} {r.unit} ({r.status.value})"
            for r in rec.results
        )
        content = (
            f"فحص {rec.test_type} بتاريخ {rec.test_date} من {rec.lab_name}: "
            f"{results_text}"
        )
        records_to_index.append({
            "id":          f"emb_{rec.id}",
            "record_id":   rec.id,
            "record_type": "lab",
            "content":     content,
        })

    # ── Medications ────────────────────────────────────────
    for med in context.medications:
        status = "نشط" if med.end_date is None else f"انتهى {med.end_date}"
        content = (
            f"دواء {med.name_ar} ({med.name_en}) {med.dose} "
            f"{med.frequency} بدأ {med.start_date} {status}"
            + (f" السبب: {med.reason}" if med.reason else "")
        )
        records_to_index.append({
            "id":          f"emb_{med.id}",
            "record_id":   med.id,
            "record_type": "medication",
            "content":     content,
        })

    # ── Symptoms ───────────────────────────────────────────
    for sym in context.symptoms:
        content = (
            f"عرض {sym.name_ar} بتاريخ {sym.date} "
            f"شدة {sym.severity_label}"
            + (f" مدة {sym.duration}" if sym.duration else "")
            + (f" ملاحظات: {sym.notes}" if sym.notes else "")
        )
        records_to_index.append({
            "id":          f"emb_{sym.id}",
            "record_id":   sym.id,
            "record_type": "symptom",
            "content":     content,
        })

    # ── Family Conditions ──────────────────────────────────
    for fam in context.family_conditions:
        age_msg = fam.age_gap_message(context.user.age) or ""
        content = (
            f"تاريخ عائلي: {fam.member.ar} — {fam.condition_ar} "
            + (f"(بدأت عمر {fam.onset_age})" if fam.onset_age else "")
            + (f" {age_msg}" if age_msg else "")
        )
        records_to_index.append({
            "id":          f"emb_{fam.id}",
            "record_id":   fam.id,
            "record_type": "family",
            "content":     content,
        })

    # ── توليد الـ Embeddings وحفظها ────────────────────────
    for record in records_to_index:
        try:
            vector = embed_text(record["content"])
            sb.table("record_embeddings").insert({
                "id":          record["id"],
                "user_id":     context.user.id,
                "record_id":   record["record_id"],
                "record_type": record["record_type"],
                "content":     record["content"],
                "embedding":   vector,
                "created_at":  datetime.now(timezone.utc).isoformat(),
            }).execute()
            saved += 1
        except Exception as e:
            print(f"فشل indexing {record['record_id']}: {e}")
            errors += 1

    return {
        "total":  len(records_to_index),
        "saved":  saved,
        "errors": errors,
    }


# ═══════════════════════════════════════════════════════════
# 3 — Retrieve
# ═══════════════════════════════════════════════════════════

def retrieve(
    context: PatientContext,
    question: str,
    top_k: int = 6,
) -> list[dict]:
    """
    يبحث في record_embeddings بـ Cosine Similarity
    ويرجع أقرب top_k سجلات للسؤال.

    المخرج: قائمة من dicts تحتوي:
    - record_id
    - record_type
    - content
    - similarity
    """
    sb = get_supabase()

    # ── حول السؤال لـ vector ───────────────────────────────
    question_vector = embed_text(question)

    # ── بحث بـ pgvector ────────────────────────────────────
    # نستخدم RPC function في Supabase للبحث بـ cosine similarity
    res = sb.rpc(
        "match_records",
        {
            "query_embedding": question_vector,
            "match_user_id":   context.user.id,
            "match_count":     top_k,
        }
    ).execute()

    if not res.data:
        # fallback: لو ما شغّلت الـ RPC، نرجع آخر السجلات
        return _fallback_retrieve(context, top_k)

    return res.data


def _fallback_retrieve(
    context: PatientContext,
    top_k: int,
) -> list[dict]:
    """
    Fallback لو الـ RPC مو شغّالة —
    يرجع آخر السجلات من الـ context مباشرة.
    """
    results = []

    for rec in context.lab_records[:3]:
        results_text = " · ".join(
            f"{r.parameter_name_ar or r.parameter_name}={r.value} ({r.status.value})"
            for r in rec.results
        )
        results.append({
            "record_id":   rec.id,
            "record_type": "lab",
            "content":     f"فحص {rec.test_type} {rec.test_date}: {results_text}",
        })

    for med in context.medications[:2]:
        results.append({
            "record_id":   med.id,
            "record_type": "medication",
            "content":     f"دواء {med.name_ar} {med.dose} بدأ {med.start_date}",
        })

    for fam in context.family_conditions[:2]:
        results.append({
            "record_id":   fam.id,
            "record_type": "family",
            "content":     f"{fam.member.ar} — {fam.condition_ar}",
        })

    return results[:top_k]
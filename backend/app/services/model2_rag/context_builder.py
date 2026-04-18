"""
context_builder.py
==================
Model 2 — Context Builder

دوره الوحيد:
1. يجلب بيانات المستخدم من Supabase عبر data_repo.py
2. يمررها لـ assembler.py لبناء timeline + parameter_series
3. يرجع PatientContext مكتمل جاهز للـ retriever و llm_engine

لا يتصل بـ Claude — هذا دور llm_engine.py
لا يبحث في embeddings — هذا دور retriever.py
"""

from __future__ import annotations

from app.repositories.data_repo            import get_patient_context
from app.services.model2_rag.assembler import assemble
from app.models.schemas                    import PatientContext


def build_context(user_id: str) -> PatientContext | None:
    """
    الدالة الرئيسية — تُستدعى من chat_pipeline.py

    المدخل:  user_id
    المخرج:  PatientContext مكتمل (مع timeline + parameter_series)
             أو None لو المستخدم غير موجود
    """

    # خطوة 1 — جلب البيانات من Supabase
    context = get_patient_context(user_id)
    if not context:
        return None

    # خطوة 2 — تجميع الـ timeline وحساب الـ deltas
    context = assemble(context)

    return context
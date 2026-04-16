"""
routes.py
=========
كل الـ API endpoints للمشروع.

الترتيب:
1. Users
2. Lab Records
3. Medications
4. Symptoms
5. Family Conditions
6. Insights
7. Pipeline (Model 3)
8. Context (للاختبار)
"""

import uuid
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.repositories.data_repo import get_supabase, get_patient_context
from app.services.model2_rag.assembler import assemble
from app.pipeline.insights_pipeline import run_insights_pipeline

router = APIRouter()


# ═══════════════════════════════════════════════════════
# ── Request Schemas (ما يرسله الـ Frontend) ──────────
# ═══════════════════════════════════════════════════════

class CreateUserRequest(BaseModel):
    name:   str
    age:    int
    gender: str  # "male" | "female"

class CreateMedicationRequest(BaseModel):
    name_ar:    str
    name_en:    Optional[str] = None
    dose:       str
    frequency:  str
    start_date: str           # "YYYY-MM-DD"
    reason:     Optional[str] = None
    end_date:   Optional[str] = None

class CreateSymptomRequest(BaseModel):
    name_ar:  str
    name_en:  Optional[str] = None
    date:     str            # "YYYY-MM-DD"
    severity: int            # 1-5
    duration: Optional[str] = None
    notes:    Optional[str] = None

class CreateFamilyConditionRequest(BaseModel):
    member:       str        # "father" | "mother" | ...
    condition_ar: str
    condition_en: Optional[str] = None
    onset_age:    Optional[int] = None
    status:       str = "active"


# ═══════════════════════════════════════════════════════
# ── 1. USERS ──────────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.post("/users")
def create_user(body: CreateUserRequest):
    """
    إنشاء مستخدم جديد.
    POST /users
    { "name": "فيصل", "age": 42, "gender": "male" }
    """
    sb = get_supabase()
    user_id = str(uuid.uuid4())

    res = sb.table("users").insert({
        "id":         user_id,
        "name":       body.name,
        "age":        body.age,
        "gender":     body.gender,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }).execute()

    if not res.data:
        raise HTTPException(status_code=500, detail="فشل إنشاء المستخدم")

    return {"user_id": user_id, "message": "تم إنشاء المستخدم"}


@router.get("/users/{user_id}")
def get_user(user_id: str):
    """
    جلب بيانات مستخدم.
    GET /users/{user_id}
    """
    sb  = get_supabase()
    res = sb.table("users").select("*").eq("id", user_id).single().execute()

    if not res.data:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")

    return res.data


# ═══════════════════════════════════════════════════════
# ── 2. LAB RECORDS ────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/records/{user_id}")
def get_records(user_id: str):
    """
    جلب كل التحاليل مرتبة من الأحدث للأقدم.
    GET /records/{user_id}
    """
    sb  = get_supabase()
    res = (
        sb.table("lab_records")
        .select("*")
        .eq("user_id", user_id)
        .order("test_date", desc=True)
        .execute()
    )
    return res.data


@router.get("/records/{user_id}/{record_id}")
def get_record_detail(user_id: str, record_id: str):
    """
    تفاصيل تحليل واحد مع كل القيم.
    GET /records/{user_id}/{record_id}
    """
    sb  = get_supabase()
    res = (
        sb.table("lab_records")
        .select("*")
        .eq("id", record_id)
        .eq("user_id", user_id)
        .single()
        .execute()
    )

    if not res.data:
        raise HTTPException(status_code=404, detail="التحليل غير موجود")

    return res.data


# ═══════════════════════════════════════════════════════
# ── 3. MEDICATIONS ────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/medications/{user_id}")
def get_medications(user_id: str):
    """
    جلب كل الأدوية (نشطة + منتهية).
    GET /medications/{user_id}
    """
    sb  = get_supabase()
    res = (
        sb.table("medications")
        .select("*")
        .eq("user_id", user_id)
        .order("start_date", desc=True)
        .execute()
    )
    return res.data


@router.post("/medications/{user_id}")
def add_medication(user_id: str, body: CreateMedicationRequest):
    """
    إضافة دواء جديد.
    POST /medications/{user_id}
    {
      "name_ar": "ميتفورمين",
      "name_en": "Metformin",
      "dose": "500mg",
      "frequency": "مرتين يومياً",
      "start_date": "2024-02-01",
      "reason": "pre-diabetes"
    }
    """
    sb     = get_supabase()
    med_id = f"med_{uuid.uuid4().hex[:12]}"

    res = sb.table("medications").insert({
        "id":         med_id,
        "user_id":    user_id,
        "name_ar":    body.name_ar,
        "name_en":    body.name_en or "",
        "dose":       body.dose,
        "frequency":  body.frequency,
        "start_date": body.start_date,
        "end_date":   body.end_date,
        "reason":     body.reason,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }).execute()

    if not res.data:
        raise HTTPException(status_code=500, detail="فشل إضافة الدواء")

    return {"med_id": med_id, "message": f"تم إضافة {body.name_ar}"}


@router.patch("/medications/{med_id}/refill")
def refill_medication(med_id: str):
    """
    تجديد الدواء — يحدّث last_refill_date.
    PATCH /medications/{med_id}/refill
    """
    sb  = get_supabase()
    today = date.today().isoformat()

    res = (
        sb.table("medications")
        .update({"last_refill_date": today})
        .eq("id", med_id)
        .execute()
    )

    return {"message": "تم تجديد الدواء", "date": today}


@router.delete("/medications/{med_id}")
def stop_medication(med_id: str):
    """
    إيقاف الدواء — soft delete يضيف end_date.
    DELETE /medications/{med_id}
    """
    sb    = get_supabase()
    today = date.today().isoformat()

    sb.table("medications").update({
        "end_date": today
    }).eq("id", med_id).execute()

    return {"message": "تم إيقاف الدواء", "end_date": today}


# ═══════════════════════════════════════════════════════
# ── 4. SYMPTOMS ───────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/symptoms/{user_id}")
def get_symptoms(user_id: str):
    """
    جلب كل الأعراض.
    GET /symptoms/{user_id}
    """
    sb  = get_supabase()
    res = (
        sb.table("symptoms")
        .select("*")
        .eq("user_id", user_id)
        .order("date", desc=True)
        .execute()
    )
    return res.data


@router.post("/symptoms/{user_id}")
def add_symptom(user_id: str, body: CreateSymptomRequest):
    """
    تسجيل عرض جديد.
    POST /symptoms/{user_id}
    {
      "name_ar": "تعب مستمر",
      "date": "2024-03-15",
      "severity": 3,
      "duration": "أسبوع"
    }
    """
    sb     = get_supabase()
    sym_id = f"sym_{uuid.uuid4().hex[:12]}"

    res = sb.table("symptoms").insert({
        "id":         sym_id,
        "user_id":    user_id,
        "name_ar":    body.name_ar,
        "name_en":    body.name_en or "",
        "date":       body.date,
        "severity":   body.severity,
        "duration":   body.duration,
        "notes":      body.notes,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }).execute()

    if not res.data:
        raise HTTPException(status_code=500, detail="فشل تسجيل العرض")

    return {"sym_id": sym_id, "message": f"تم تسجيل {body.name_ar}"}


# ═══════════════════════════════════════════════════════
# ── 5. FAMILY CONDITIONS ──────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/family/{user_id}")
def get_family(user_id: str):
    """
    جلب التاريخ العائلي كاملاً.
    GET /family/{user_id}
    """
    sb  = get_supabase()
    res = (
        sb.table("family_conditions")
        .select("*")
        .eq("user_id", user_id)
        .execute()
    )
    return res.data


@router.post("/family/{user_id}")
def add_family_condition(user_id: str, body: CreateFamilyConditionRequest):
    """
    إضافة حالة مرضية لفرد عائلي.
    POST /family/{user_id}
    {
      "member": "father",
      "condition_ar": "سكري النوع الثاني",
      "condition_en": "Type 2 Diabetes",
      "onset_age": 45
    }
    """
    sb     = get_supabase()
    fam_id = f"fam_{uuid.uuid4().hex[:12]}"

    res = sb.table("family_conditions").insert({
        "id":           fam_id,
        "user_id":      user_id,
        "member":       body.member,
        "condition_ar": body.condition_ar,
        "condition_en": body.condition_en or "",
        "onset_age":    body.onset_age,
        "status":       body.status,
        "created_at":   datetime.now(timezone.utc).isoformat(),
    }).execute()

    if not res.data:
        raise HTTPException(status_code=500, detail="فشل إضافة الحالة العائلية")

    return {"fam_id": fam_id, "message": f"تم إضافة {body.condition_ar}"}


@router.delete("/family/{fam_id}")
def delete_family_condition(fam_id: str):
    """
    حذف حالة مرضية عائلية.
    DELETE /family/{fam_id}
    """
    sb = get_supabase()
    sb.table("family_conditions").delete().eq("id", fam_id).execute()
    return {"message": "تم الحذف"}


# ═══════════════════════════════════════════════════════
# ── 6. INSIGHTS ───────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/insights/{user_id}")
def get_insights(user_id: str):
    """
    جلب كل الـ insights النشطة (is_dismissed = false).
    GET /insights/{user_id}
    """
    sb  = get_supabase()
    res = (
        sb.table("insights")
        .select("*")
        .eq("user_id", user_id)
        .eq("is_dismissed", False)
        .order("created_at", desc=True)
        .execute()
    )
    return res.data


@router.patch("/insights/{ins_id}/dismiss")
def dismiss_insight(ins_id: str):
    """
    إخفاء insight من الـ Dashboard.
    PATCH /insights/{ins_id}/dismiss
    """
    sb = get_supabase()
    sb.table("insights").update({
        "is_dismissed": True
    }).eq("id", ins_id).execute()

    return {"message": "تم إخفاء الـ insight"}


# ═══════════════════════════════════════════════════════
# ── 7. PIPELINE — Model 3 ─────────────────────────────
# ═══════════════════════════════════════════════════════

@router.post("/insights/run/{user_id}")
def run_insights(user_id: str):
    """
    تشغيل Model 3 يدوياً لمستخدم.
    POST /insights/run/{user_id}

    يشتغل تلقائياً عند رفع تحليل جديد،
    لكن يمكن استدعاؤه يدوياً للاختبار.
    """
    result = run_insights_pipeline(user_id)
    return result


# ═══════════════════════════════════════════════════════
# ── 8. CONTEXT — للاختبار ─────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/context/{user_id}")
def get_context(user_id: str):
    """
    جلب PatientContext كاملاً مع الـ timeline.
    GET /context/{user_id}
    للاختبار — يظهر كل البيانات المجمّعة.
    """
    context = get_patient_context(user_id)
    if not context:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")

    context = assemble(context)

    return {
        "user":              context.user.model_dump(),
        "lab_records_count": len(context.lab_records),
        "medications_count": len(context.medications),
        "symptoms_count":    len(context.symptoms),
        "family_count":      len(context.family_conditions),
        "timeline_count":    len(context.timeline),
        "series_count":      len(context.parameter_series),
        "timeline": [
            {
                "date":  str(e.date),
                "type":  e.type.value,
                "title": e.title,
            }
            for e in context.timeline
        ],
        "series": [
            {
                "parameter": s.parameter_name,
                "trend":     s.trend.value,
                "summary":   s.trend_summary_ar,
            }
            for s in context.parameter_series
        ],
    }
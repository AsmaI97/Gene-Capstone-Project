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
import os
import json
from datetime import date, datetime, timezone
from typing import Optional
from urllib import request, error, parse

from fastapi import APIRouter, Depends, HTTPException, File, Form, UploadFile
from pydantic import BaseModel

from app.repositories.data_repo import get_supabase, get_patient_context
from app.services.model2_rag.assembler import assemble
from app.pipeline.insights_pipeline import run_insights_pipeline
from app.services.reminder_engine import (
    dispatch_due_medication_reminders,
    get_recent_reminder_events,
)
from app.services.model1_extraction.vlm_engine import extract_convert_store_lab_report
from app.services.model1_extraction.exceptions import (
    ExtractionConfigError,
    ExtractionProviderError,
    ExtractionRequestError,
    ExtractionResponseParseError,
    ExtractionValidationError,
)
from app.api.auth_dependencies import (
    get_current_user_id,
    require_same_user,
    row_belongs_to_user,
)

router = APIRouter()

def _supabase_auth_request(
    endpoint: str,
    payload: Optional[dict] = None,
    query: Optional[dict] = None,
    method: str = "POST",
    bearer_token: Optional[str] = None,
) -> dict:
    """
    Call Supabase Auth REST API directly to support refresh/password reset flows.
    """
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        raise HTTPException(status_code=500, detail="Supabase environment is not configured")

    query_str = ""
    if query:
        query_str = "?" + parse.urlencode(query)

    url = f"{supabase_url}/auth/v1/{endpoint}{query_str}"
    req_headers = {
        "apikey": supabase_key,
        "Authorization": f"Bearer {bearer_token or supabase_key}",
        "Content-Type": "application/json",
    }
    body = json.dumps(payload or {}).encode("utf-8") if method in ("POST", "PUT", "PATCH") else None

    req = request.Request(
        url=url,
        data=body,
        headers=req_headers,
        method=method,
    )
    try:
        with request.urlopen(req) as response:
            data = response.read().decode("utf-8")
            return json.loads(data) if data else {}
    except error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8")
        try:
            parsed = json.loads(err_body) if err_body else {}
            message = parsed.get("msg") or parsed.get("error_description") or parsed.get("error")
        except Exception:
            message = err_body
        raise HTTPException(status_code=http_err.code, detail=message or "Supabase auth error") from http_err
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Supabase auth request failed: {exc}") from exc


# ═══════════════════════════════════════════════════════
# ── Request Schemas (ما يرسله الـ Frontend) ──────────
# ═══════════════════════════════════════════════════════

class CreateUserRequest(BaseModel):
    name:   str
    age:    int
    gender: str  # "male" | "female"

class AuthSignupRequest(BaseModel):
    email: str
    password: str
    name: str
    age: int
    gender: str


class AuthSigninRequest(BaseModel):
    email: str
    password: str


class AuthRefreshRequest(BaseModel):
    refresh_token: str


class PasswordResetRequest(BaseModel):
    email: str
    redirect_to: Optional[str] = None


class PasswordResetConfirmRequest(BaseModel):
    access_token: str
    new_password: str

class CreateMedicationRequest(BaseModel):
    name_ar:    str
    name_en:    Optional[str] = None
    dose:       str
    frequency:  str
    start_date: str           # "YYYY-MM-DD"
    reason:     Optional[str] = None
    end_date:   Optional[str] = None
    refill_cycle_days: Optional[int] = None
    reminder_time: Optional[str] = None     # "HH:MM"
    reminder_enabled: bool = True


class MedicationAdherenceRequest(BaseModel):
    status: str               # "taken" | "skipped"
    logged_date: Optional[str] = None  # "YYYY-MM-DD", default today


class MedicationReminderUpdateRequest(BaseModel):
    reminder_time: Optional[str] = None
    reminder_enabled: Optional[bool] = None
    refill_cycle_days: Optional[int] = None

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


class UpdateFamilyConditionRequest(BaseModel):
    member: Optional[str] = None
    condition_ar: Optional[str] = None
    condition_en: Optional[str] = None
    onset_age: Optional[int] = None
    status: Optional[str] = None


def _recalculate_family_risk(user_id: str) -> dict:
    """
    Re-run current AI insights pipeline to refresh family-linked risk context.
    """
    try:
        result = run_insights_pipeline(user_id, triggered_by="family_update")
        return {
            "ok": True,
            "saved": result.get("saved", 0),
            "raw": result.get("raw", 0),
            "skipped": result.get("error") == "insufficient_longitudinal_data",
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _trigger_insights_refresh(user_id: str, source: str) -> dict:
    """
    Unified helper for event-driven insights refresh on new data writes.
    """
    try:
        result = run_insights_pipeline(user_id, triggered_by=source)
        return {
            "ok": True,
            "saved": result.get("saved", 0),
            "raw": result.get("raw", 0),
            "skipped": result.get("error") == "insufficient_longitudinal_data",
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ═══════════════════════════════════════════════════════
# ── 1. USERS ──────────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.post("/auth/signup")
def signup(body: AuthSignupRequest):
    """
    Create a real account using Supabase Auth, then bootstrap user profile.
    """
    sb = get_supabase()
    try:
        auth_res = sb.auth.sign_up({"email": body.email, "password": body.password})
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Signup failed: {exc}") from exc

    auth_user = getattr(auth_res, "user", None)
    if not auth_user or not getattr(auth_user, "id", None):
        raise HTTPException(status_code=400, detail="Signup failed: no auth user returned")

    user_id = auth_user.id

    # Create profile if not already present (idempotent for retries).
    existing = sb.table("users").select("id").eq("id", user_id).limit(1).execute()
    if not existing.data:
        res = sb.table("users").insert({
            "id": user_id,
            "name": body.name,
            "age": body.age,
            "gender": body.gender,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }).execute()
        if not res.data:
            raise HTTPException(status_code=500, detail="Account created but profile creation failed")

    session = getattr(auth_res, "session", None)
    return {
        "user_id": user_id,
        "access_token": getattr(session, "access_token", None),
        "refresh_token": getattr(session, "refresh_token", None),
        "token_type": "bearer",
        "message": "Signup successful",
    }


@router.post("/auth/signin")
def signin(body: AuthSigninRequest):
    """
    Sign in with email/password and return access/refresh tokens.
    """
    sb = get_supabase()
    try:
        auth_res = sb.auth.sign_in_with_password(
            {"email": body.email, "password": body.password}
        )
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Signin failed: {exc}") from exc

    auth_user = getattr(auth_res, "user", None)
    session = getattr(auth_res, "session", None)
    user_id = getattr(auth_user, "id", None)
    if not user_id or not session:
        raise HTTPException(status_code=401, detail="Signin failed: invalid credentials")

    profile = sb.table("users").select("id").eq("id", user_id).limit(1).execute()
    return {
        "user_id": user_id,
        "access_token": getattr(session, "access_token", None),
        "refresh_token": getattr(session, "refresh_token", None),
        "token_type": "bearer",
        "profile_exists": bool(profile.data),
        "message": "Signin successful",
    }


@router.post("/auth/refresh")
def refresh_session(body: AuthRefreshRequest):
    """
    Exchange refresh token for a new access token.
    """
    if not body.refresh_token:
        raise HTTPException(status_code=400, detail="refresh_token is required")

    refreshed = _supabase_auth_request(
        endpoint="token",
        payload={"refresh_token": body.refresh_token},
        query={"grant_type": "refresh_token"},
    )

    access_token = refreshed.get("access_token")
    refresh_token = refreshed.get("refresh_token")
    user = refreshed.get("user") or {}
    user_id = user.get("id")

    if not access_token or not user_id:
        raise HTTPException(status_code=401, detail="Failed to refresh session")

    return {
        "user_id": user_id,
        "access_token": access_token,
        "refresh_token": refresh_token or body.refresh_token,
        "token_type": "bearer",
        "message": "Session refreshed",
    }


@router.post("/auth/password-reset/request")
def request_password_reset(body: PasswordResetRequest):
    """
    Request a password-reset email via Supabase Auth.
    """
    if not body.email:
        raise HTTPException(status_code=400, detail="email is required")

    payload = {"email": body.email}
    if body.redirect_to:
        payload["redirect_to"] = body.redirect_to

    _supabase_auth_request(endpoint="recover", payload=payload)
    return {"message": "If the account exists, a password reset email has been sent"}


@router.post("/auth/password-reset/confirm")
def confirm_password_reset(body: PasswordResetConfirmRequest):
    """
    Confirm reset by setting a new password using recovery access token.
    """
    if not body.access_token:
        raise HTTPException(status_code=400, detail="access_token is required")
    if not body.new_password or len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="new_password must be at least 8 characters")

    _supabase_auth_request(
        endpoint="user",
        payload={"password": body.new_password},
        method="PUT",
        bearer_token=body.access_token,
    )
    return {"message": "Password updated successfully"}


@router.get("/auth/me")
def auth_me(current_user_id: str = Depends(get_current_user_id)):
    sb = get_supabase()
    profile = sb.table("users").select("*").eq("id", current_user_id).limit(1).execute()
    return {
        "user_id": current_user_id,
        "profile": profile.data[0] if profile.data else None,
    }


@router.post("/users")
def create_user(body: CreateUserRequest, current_user_id: str = Depends(get_current_user_id)):
    """
    إنشاء / تحديث بروفايل المستخدم الحالي.
    POST /users
    { "name": "فيصل", "age": 42, "gender": "male" }
    """
    sb = get_supabase()
    upsert_payload = {
        "id": current_user_id,
        "name": body.name,
        "age": body.age,
        "gender": body.gender,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    res = sb.table("users").upsert(upsert_payload, on_conflict="id").execute()

    if not res.data:
        raise HTTPException(status_code=500, detail="فشل إنشاء المستخدم")

    return {"user_id": current_user_id, "message": "تم إنشاء/تحديث المستخدم"}


@router.get("/users/{user_id}")
def get_user(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    جلب بيانات مستخدم.
    GET /users/{user_id}
    """
    require_same_user(user_id, current_user_id)
    sb  = get_supabase()
    res = sb.table("users").select("*").eq("id", user_id).single().execute()

    if not res.data:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")

    return res.data


# ═══════════════════════════════════════════════════════
# ── 2. LAB RECORDS ────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/records/{user_id}")
def get_records(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    جلب كل التحاليل مرتبة من الأحدث للأقدم.
    GET /records/{user_id}
    """
    require_same_user(user_id, current_user_id)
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
def get_record_detail(
    user_id: str, record_id: str, current_user_id: str = Depends(get_current_user_id)
):
    """
    تفاصيل تحليل واحد مع كل القيم.
    GET /records/{user_id}/{record_id}
    """
    require_same_user(user_id, current_user_id)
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


@router.post("/records/{user_id}/extract")
async def extract_record_from_image(
    user_id: str,
    file: UploadFile = File(...),
    extra_instructions: Optional[str] = Form(None),
    context: Optional[str] = Form(None),
    current_user_id: str = Depends(get_current_user_id),
):
    """
    Upload a lab report image and run Model-1 extraction with privacy masking.
    Returns a completed checklist so the frontend can display pipeline progress.
    """
    require_same_user(user_id, current_user_id)

    checklist: list[dict] = []

    def progress(step_id: str, label: str) -> None:
        checklist.append({"id": step_id, "label": label, "done": True})

    raw_bytes = await file.read()
    content_type = file.content_type or ""
    progress("read_upload", "Read uploaded lab image")

    try:
        records = await extract_convert_store_lab_report(
            user_id=user_id,
            image_bytes=raw_bytes,
            content_type=content_type,
            extra_instructions=extra_instructions,
            context=context,
            progress_callback=progress,
        )
    except ExtractionRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ExtractionValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ExtractionResponseParseError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ExtractionProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ExtractionConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    refresh = _trigger_insights_refresh(user_id, source="lab_report_extract")
    return {
        "message": "Lab report extracted and saved",
        "saved_records": len(records),
        "records": [r.model_dump(mode="json") for r in records],
        "checklist": checklist,
        "insights_refreshed": refresh,
    }


# ═══════════════════════════════════════════════════════
# ── 3. MEDICATIONS ────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/medications/{user_id}")
def get_medications(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    جلب كل الأدوية (نشطة + منتهية).
    GET /medications/{user_id}
    """
    require_same_user(user_id, current_user_id)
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
def add_medication(
    user_id: str,
    body: CreateMedicationRequest,
    current_user_id: str = Depends(get_current_user_id),
):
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
    require_same_user(user_id, current_user_id)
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
        "refill_cycle_days": body.refill_cycle_days,
        "reminder_time": body.reminder_time,
        "reminder_enabled": body.reminder_enabled,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }).execute()

    if not res.data:
        raise HTTPException(status_code=500, detail="فشل إضافة الدواء")

    refresh = _trigger_insights_refresh(user_id, source="medication_write")
    return {
        "med_id": med_id,
        "message": f"تم إضافة {body.name_ar}",
        "insights_refreshed": refresh,
    }


@router.get("/medications/{user_id}/adherence/today")
def get_today_adherence(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    Returns today's adherence entries keyed by medication.
    """
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    today = date.today().isoformat()
    res = (
        sb.table("medication_adherence")
        .select("medication_id,status,logged_date")
        .eq("user_id", user_id)
        .eq("logged_date", today)
        .execute()
    )
    return {
        "date": today,
        "entries": res.data or [],
    }


@router.post("/medications/{med_id}/adherence")
def log_medication_adherence(
    med_id: str,
    body: MedicationAdherenceRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    """
    Log took/skipped for a medication on a specific date (defaults today).
    """
    if body.status not in {"taken", "skipped"}:
        raise HTTPException(status_code=400, detail="status must be 'taken' or 'skipped'")
    if not row_belongs_to_user("medications", med_id, current_user_id):
        raise HTTPException(status_code=404, detail="Medication not found")

    logged_date = body.logged_date or date.today().isoformat()
    sb = get_supabase()
    existing = (
        sb.table("medication_adherence")
        .select("id")
        .eq("user_id", current_user_id)
        .eq("medication_id", med_id)
        .eq("logged_date", logged_date)
        .limit(1)
        .execute()
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    if existing.data:
        row_id = existing.data[0]["id"]
        sb.table("medication_adherence").update({
            "status": body.status,
            "updated_at": now_iso,
        }).eq("id", row_id).execute()
    else:
        sb.table("medication_adherence").insert({
            "id": f"adh_{uuid.uuid4().hex[:12]}",
            "user_id": current_user_id,
            "medication_id": med_id,
            "status": body.status,
            "logged_date": logged_date,
            "created_at": now_iso,
            "updated_at": now_iso,
        }).execute()

    return {"message": "Adherence updated", "medication_id": med_id, "status": body.status, "logged_date": logged_date}


@router.patch("/medications/{med_id}/reminder")
def update_medication_reminder(
    med_id: str,
    body: MedicationReminderUpdateRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    """
    Update reminder configuration for a medication.
    """
    if not row_belongs_to_user("medications", med_id, current_user_id):
        raise HTTPException(status_code=404, detail="Medication not found")

    patch: dict = {}
    if body.reminder_time is not None:
        patch["reminder_time"] = body.reminder_time
    if body.reminder_enabled is not None:
        patch["reminder_enabled"] = body.reminder_enabled
    if body.refill_cycle_days is not None:
        patch["refill_cycle_days"] = body.refill_cycle_days

    if not patch:
        raise HTTPException(status_code=400, detail="No reminder fields provided")

    sb = get_supabase()
    sb.table("medications").update(patch).eq("id", med_id).execute()
    return {"message": "Reminder configuration updated", "medication_id": med_id, "updates": patch}


@router.get("/reminders/{user_id}/due")
def get_due_reminders(
    user_id: str,
    at: Optional[str] = None,
    current_user_id: str = Depends(get_current_user_id),
):
    """
    Reminder-ready endpoint for notification engine/mobile workers.
    """
    require_same_user(user_id, current_user_id)
    target_time = at or datetime.now().strftime("%H:%M")
    sb = get_supabase()
    res = (
        sb.table("medications")
        .select("id,name_ar,dose,frequency,reminder_time,reminder_enabled")
        .eq("user_id", user_id)
        .eq("reminder_enabled", True)
        .eq("reminder_time", target_time)
        .is_("end_date", "null")
        .execute()
    )
    return {
        "at": target_time,
        "count": len(res.data or []),
        "medications": res.data or [],
    }


@router.post("/notifications/reminders/dispatch/{user_id}")
def dispatch_user_due_reminders(
    user_id: str,
    at: Optional[str] = None,
    current_user_id: str = Depends(get_current_user_id),
):
    """
    Manual trigger to dispatch due reminders for a user (for testing/mobile workers).
    """
    require_same_user(user_id, current_user_id)
    return dispatch_due_medication_reminders(at=at, user_id=user_id, source="manual")


@router.get("/notifications/reminders/events/{user_id}")
def list_user_reminder_events(
    user_id: str,
    limit: int = 50,
    current_user_id: str = Depends(get_current_user_id),
):
    """
    Retrieve recently dispatched reminder events (in-memory log).
    """
    require_same_user(user_id, current_user_id)
    safe_limit = min(max(limit, 1), 200)
    return {
        "count": safe_limit,
        "events": get_recent_reminder_events(user_id=user_id, limit=safe_limit),
    }


@router.patch("/medications/{med_id}/refill")
def refill_medication(med_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    تجديد الدواء — يحدّث last_refill_date.
    PATCH /medications/{med_id}/refill
    """
    if not row_belongs_to_user("medications", med_id, current_user_id):
        raise HTTPException(status_code=404, detail="Medication not found")
    sb  = get_supabase()
    today = date.today().isoformat()

    res = (
        sb.table("medications")
        .update({"last_refill_date": today})
        .eq("id", med_id)
        .execute()
    )

    user_res = sb.table("medications").select("user_id").eq("id", med_id).limit(1).execute()
    owner_id = user_res.data[0]["user_id"] if user_res.data else current_user_id
    refresh = _trigger_insights_refresh(owner_id, source="medication_refill")
    return {"message": "تم تجديد الدواء", "date": today, "insights_refreshed": refresh}


@router.delete("/medications/{med_id}")
def stop_medication(med_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    إيقاف الدواء — soft delete يضيف end_date.
    DELETE /medications/{med_id}
    """
    if not row_belongs_to_user("medications", med_id, current_user_id):
        raise HTTPException(status_code=404, detail="Medication not found")
    sb    = get_supabase()
    today = date.today().isoformat()

    sb.table("medications").update({
        "end_date": today
    }).eq("id", med_id).execute()

    user_res = sb.table("medications").select("user_id").eq("id", med_id).limit(1).execute()
    owner_id = user_res.data[0]["user_id"] if user_res.data else current_user_id
    refresh = _trigger_insights_refresh(owner_id, source="medication_stop")
    return {"message": "تم إيقاف الدواء", "end_date": today, "insights_refreshed": refresh}


# ═══════════════════════════════════════════════════════
# ── 4. SYMPTOMS ───────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/symptoms/{user_id}")
def get_symptoms(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    جلب كل الأعراض.
    GET /symptoms/{user_id}
    """
    require_same_user(user_id, current_user_id)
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
def add_symptom(
    user_id: str, body: CreateSymptomRequest, current_user_id: str = Depends(get_current_user_id)
):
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
    require_same_user(user_id, current_user_id)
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

    refresh = _trigger_insights_refresh(user_id, source="symptom_write")
    return {
        "sym_id": sym_id,
        "message": f"تم تسجيل {body.name_ar}",
        "insights_refreshed": refresh,
    }


# ═══════════════════════════════════════════════════════
# ── 5. FAMILY CONDITIONS ──────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/family/{user_id}")
def get_family(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    جلب التاريخ العائلي كاملاً.
    GET /family/{user_id}
    """
    require_same_user(user_id, current_user_id)
    sb  = get_supabase()
    res = (
        sb.table("family_conditions")
        .select("*")
        .eq("user_id", user_id)
        .execute()
    )
    return res.data


@router.post("/family/{user_id}")
def add_family_condition(
    user_id: str,
    body: CreateFamilyConditionRequest,
    current_user_id: str = Depends(get_current_user_id),
):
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
    require_same_user(user_id, current_user_id)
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

    recalc = _recalculate_family_risk(user_id)
    return {
        "fam_id": fam_id,
        "message": f"تم إضافة {body.condition_ar}",
        "risk_recalculated": recalc,
    }


@router.patch("/family/{fam_id}")
def update_family_condition(
    fam_id: str,
    body: UpdateFamilyConditionRequest,
    current_user_id: str = Depends(get_current_user_id),
):
    """
    تحديث حالة مرضية عائلية (العضو/المرض/العمر/الحالة).
    PATCH /family/{fam_id}
    """
    if not row_belongs_to_user("family_conditions", fam_id, current_user_id):
        raise HTTPException(status_code=404, detail="Family condition not found")

    patch: dict = {}
    if body.member is not None:
        patch["member"] = body.member
    if body.condition_ar is not None:
        patch["condition_ar"] = body.condition_ar
    if body.condition_en is not None:
        patch["condition_en"] = body.condition_en
    if body.onset_age is not None:
        patch["onset_age"] = body.onset_age
    if body.status is not None:
        patch["status"] = body.status

    if not patch:
        raise HTTPException(status_code=400, detail="No update fields provided")

    sb = get_supabase()
    sb.table("family_conditions").update(patch).eq("id", fam_id).execute()
    recalc = _recalculate_family_risk(current_user_id)
    return {
        "fam_id": fam_id,
        "message": "تم تحديث الحالة العائلية",
        "updates": patch,
        "risk_recalculated": recalc,
    }


@router.delete("/family/{fam_id}")
def delete_family_condition(fam_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    حذف حالة مرضية عائلية.
    DELETE /family/{fam_id}
    """
    if not row_belongs_to_user("family_conditions", fam_id, current_user_id):
        raise HTTPException(status_code=404, detail="Family condition not found")
    sb = get_supabase()
    row = (
        sb.table("family_conditions")
        .select("user_id")
        .eq("id", fam_id)
        .limit(1)
        .execute()
    )
    owner_id = row.data[0]["user_id"] if row.data else current_user_id
    sb.table("family_conditions").delete().eq("id", fam_id).execute()
    recalc = _recalculate_family_risk(owner_id)
    return {
        "message": "تم الحذف",
        "risk_recalculated": recalc,
    }


# ═══════════════════════════════════════════════════════
# ── 6. INSIGHTS ───────────────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/insights/{user_id}")
def get_insights(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    جلب كل الـ insights النشطة (is_dismissed = false).
    GET /insights/{user_id}
    """
    require_same_user(user_id, current_user_id)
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
def dismiss_insight(ins_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    إخفاء insight من الـ Dashboard.
    PATCH /insights/{ins_id}/dismiss
    """
    if not row_belongs_to_user("insights", ins_id, current_user_id):
        raise HTTPException(status_code=404, detail="Insight not found")
    sb = get_supabase()
    sb.table("insights").update({
        "is_dismissed": True
    }).eq("id", ins_id).execute()

    return {"message": "تم إخفاء الـ insight"}


# ═══════════════════════════════════════════════════════
# ── 7. PIPELINE — Model 3 ─────────────────────────────
# ═══════════════════════════════════════════════════════

@router.post("/insights/run/{user_id}")
def run_insights(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    تشغيل Model 3 يدوياً لمستخدم.
    POST /insights/run/{user_id}

    يشتغل تلقائياً عند رفع تحليل جديد،
    لكن يمكن استدعاؤه يدوياً للاختبار.
    """
    require_same_user(user_id, current_user_id)
    result = run_insights_pipeline(user_id, triggered_by="manual_api")
    return result


# ═══════════════════════════════════════════════════════
# ── 8. CONTEXT — للاختبار ─────────────────────────────
# ═══════════════════════════════════════════════════════

@router.get("/context/{user_id}")
def get_context(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    """
    جلب PatientContext كاملاً مع الـ timeline.
    GET /context/{user_id}
    للاختبار — يظهر كل البيانات المجمّعة.
    """
    require_same_user(user_id, current_user_id)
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

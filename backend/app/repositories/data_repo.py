"""
database.py
===========
Supabase connection + five fetch functions.
Returns Pydantic models ready for the pipeline.

get_user()                ← جدول users
get_lab_records()         ← جدول lab_records
get_medications()         ← جدول medications
get_symptoms()            ← جدول symptoms
get_family_conditions()   ← جدول family_conditions
get_previous_insights()   ← جدول insights
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime
from dotenv import load_dotenv
from supabase import create_client, Client
from backend.app.domain.schemas import (
    UserProfile,
    LabRecord, LabResult, LabStatus,
    Medication,
    Symptom,
    FamilyCondition, FamilyMember,
    PreviousInsight, FindingType,
    PatientContext,
)

load_dotenv()


def _parse_iso_datetime_from_db(value: str) -> datetime:
    """
    Postgres/Supabase often returns fractional seconds with 1–5 digits (e.g. .85334).
    Python's datetime.fromisoformat() rejects some of these; normalize to 6-digit μs.
    """
    s = (value or "").strip()
    if not s:
        raise ValueError("empty datetime string")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    m = re.match(
        r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?([+-]\d{2}:\d{2})?$",
        s,
    )
    if not m:
        return datetime.fromisoformat(s)
    base, frac, tz = m.group(1), m.group(2), m.group(3) or ""
    if frac:
        digits = frac[1:]
        if len(digits) < 6:
            digits = digits + "0" * (6 - len(digits))
        elif len(digits) > 6:
            digits = digits[:6]
        s = f"{base}.{digits}{tz}"
    else:
        s = f"{base}{tz}"
    return datetime.fromisoformat(s)


# ── Supabase client ──────────────────────────────────────────
def get_supabase() -> Client:
    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_KEY"]
    return create_client(url, key)


# ── 1. User ──────────────────────────────────────────────────
def get_user(user_id: str) -> UserProfile | None:
    sb = get_supabase()
    res = sb.table("users").select("*").eq("id", user_id).single().execute()
    if not res.data:
        return None
    d = res.data
    return UserProfile(
        id=d["id"],
        name=d["name"],
        age=d["age"],
        gender=d["gender"],
    )


# ── 2. Lab Records ───────────────────────────────────────────
def get_lab_records(user_id: str) -> list[LabRecord]:
    sb = get_supabase()
    res = (
        sb.table("lab_records")
        .select("*")
        .eq("user_id", user_id)
        .order("test_date", desc=False)
        .execute()
    )
    records = []
    for d in res.data:
        results = [
            LabResult(
                parameter_name=r["parameter_name"],
                parameter_name_ar=r.get("parameter_name_ar"),
                value=float(r["value"]),
                unit=r["unit"],
                reference_range_low=float(r["reference_range_low"]),
                reference_range_high=float(r["reference_range_high"]),
                status=LabStatus(r["status"]),
                deviation_pct=r.get("deviation_pct"),
                is_critical=r.get("is_critical", False),
            )
            for r in (d["results"] or [])
        ]
        records.append(
            LabRecord(
                id=d["id"],
                lab_name=d["lab_name"],
                test_date=date.fromisoformat(d["test_date"]),
                test_type=d["test_type"],
                results=results,
            )
        )
    return records


# ── 3. Medications ───────────────────────────────────────────
def get_medications(user_id: str) -> list[Medication]:
    sb = get_supabase()
    res = (
        sb.table("medications")
        .select("*")
        .eq("user_id", user_id)
        .execute()
    )
    meds = []
    for d in res.data:
        meds.append(
            Medication(
                id=d["id"],
                name_en=d["name_en"],
                name_ar=d["name_ar"],
                dose=d["dose"],
                frequency=d["frequency"],
                start_date=date.fromisoformat(d["start_date"]),
                end_date=date.fromisoformat(d["end_date"]) if d.get("end_date") else None,
                reason=d.get("reason"),
            )
        )
    return meds


# ── 4. Symptoms ──────────────────────────────────────────────
def get_symptoms(user_id: str) -> list[Symptom]:
    sb = get_supabase()
    res = (
        sb.table("symptoms")
        .select("*")
        .eq("user_id", user_id)
        .order("date", desc=False)
        .execute()
    )
    symptoms = []
    for d in res.data:
        symptoms.append(
            Symptom(
                id=d["id"],
                date=date.fromisoformat(d["date"]),
                name_ar=d["name_ar"],
                name_en=d.get("name_en"),
                severity=d["severity"],
                duration=d.get("duration"),
                notes=d.get("notes"),
            )
        )
    return symptoms


# ── 5. Family Conditions ─────────────────────────────────────
def get_family_conditions(user_id: str) -> list[FamilyCondition]:
    sb = get_supabase()
    res = (
        sb.table("family_conditions")
        .select("*")
        .eq("user_id", user_id)
        .execute()
    )
    conditions = []
    for d in res.data:
        try:
            member = FamilyMember(d["member"])
        except ValueError:
            member = FamilyMember.other
        conditions.append(
            FamilyCondition(
                id=d["id"],
                member=member,
                condition_en=d["condition_en"],
                condition_ar=d["condition_ar"],
                onset_age=d.get("onset_age"),
                status=d.get("status", "active"),
            )
        )
    return conditions


# ── 6. Previous Insights ─────────────────────────────────────
def get_previous_insights(user_id: str) -> list[PreviousInsight]:
    sb = get_supabase()
    res = (
        sb.table("insights")
        .select("*")
        .eq("user_id", user_id)
        .eq("is_dismissed", False)
        .order("created_at", desc=True)
        .limit(20)
        .execute()
    )
    insights = []
    for d in res.data:
        try:
            finding_type = FindingType(d["type"])
        except ValueError:
            finding_type = FindingType.trend
        insights.append(
            PreviousInsight(
                id=d["id"],
                type=finding_type,
                summary_ar=d["summary_ar"],
                created_at=_parse_iso_datetime_from_db(d["created_at"]),
                record_ids=d.get("evidence_record_ids") or [],
            )
        )
    return insights


# ── Main: get full PatientContext ────────────────────────────
def get_patient_context(user_id: str) -> PatientContext | None:
    """
    Fetches all data for a user and returns a PatientContext.
    This is the single function called by the pipeline.
    """
    user = get_user(user_id)
    if not user:
        return None

    return PatientContext(
        user=user,
        lab_records=get_lab_records(user_id),
        medications=get_medications(user_id),
        symptoms=get_symptoms(user_id),
        family_conditions=get_family_conditions(user_id),
        previous_insights=get_previous_insights(user_id),
    )


def insert_lab_records(user_id: str, records: list[LabRecord]) -> None:
    """
    Store extracted lab records into Supabase.

    Schema expectation (aligned with get_lab_records()):
      - lab_records table columns: id, user_id, lab_name, test_date, test_type, results
      - results: JSON array of dicts containing keys expected by LabResult construction
    """
    if not records:
        return

    sb = get_supabase()

    rows: list[dict] = []
    for rec in records:
        rows.append(
            {
                "id": rec.id,
                "user_id": user_id,
                "lab_name": rec.lab_name,
                "test_date": rec.test_date.isoformat(),
                "test_type": rec.test_type,
                "results": [
                    {
                        "parameter_name": r.parameter_name,
                        "parameter_name_ar": r.parameter_name_ar,
                        "value": r.value,
                        "unit": r.unit,
                        "reference_range_low": r.reference_range_low,
                        "reference_range_high": r.reference_range_high,
                        "status": r.status.value,
                        "deviation_pct": r.deviation_pct,
                        "is_critical": r.is_critical,
                    }
                    for r in rec.results
                ],
            }
        )

    sb.table("lab_records").insert(rows).execute()
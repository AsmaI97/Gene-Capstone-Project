"""
schemas.py
==========
All Pydantic schemas for the Sehhati project.

Imports enums from models.py.
Used by: data_repo.py, assembler.py, retriever.py,
         llm_engine.py, validator.py, pipeline files.

Input types (raw data from DB):
  1. LabRecord       — from Model 1 (VLM Team output)
  2. Medication      — user medications
  3. Symptom         — logged symptoms
  4. FamilyCondition — family health history
  5. PreviousInsight — past insights (to avoid repeating)

Assembled types (built by assembler.py):
  6. TimelineEvent   — unified chronological event
  7. ParameterSeries — computed time-series per lab parameter

Output types (produced by llm_engine.py):
  8. Finding         — single insight with evidence
  9. LLMResponse     — full structured LLM response

Context:
  10. UserProfile    — user basic info
  11. PatientContext — everything assembled together
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, model_validator

from app.models.models import (
    LabStatus,
    EventType,
    TrendDirection,
    FindingType,
    Severity,
    MedicationStatus,
    FamilyMember,
)


# ─────────────────────────────────────────────
# 1 — Lab Record (from Model 1)
# ─────────────────────────────────────────────

class LabResult(BaseModel):
    """Single parameter inside a lab report."""
    parameter_name:       str
    parameter_name_ar:    Optional[str] = None
    value:                float
    unit:                 str
    reference_range_low:  float
    reference_range_high: float
    status:               LabStatus
    deviation_pct:        Optional[float] = None
    is_critical:          bool = False

    @model_validator(mode="after")
    def _infer_ar_name(self) -> LabResult:
        _lookup = {
            "Vitamin D":   "فيتامين د",
            "HbA1c":       "سكر التراكمي",
            "Hemoglobin":  "هيموغلوبين",
            "TSH":         "هرمون الغدة الدرقية",
            "Cholesterol": "كوليسترول",
            "LDL":         "كوليسترول الضار",
            "HDL":         "كوليسترول النافع",
            "Glucose":     "سكر الدم",
            "Creatinine":  "كرياتينين",
            "Iron":        "حديد",
            "Ferritin":    "فيريتين",
        }
        if not self.parameter_name_ar:
            self.parameter_name_ar = _lookup.get(self.parameter_name)
        return self


class LabRecord(BaseModel):
    """Full lab report — direct output from Model 1."""
    id:             str
    lab_name:       str
    test_date:      date
    test_type:      str
    results:        list[LabResult]
    abnormal_count: int  = 0
    has_critical:   bool = False

    @model_validator(mode="after")
    def _compute_counts(self) -> LabRecord:
        self.abnormal_count = sum(
            1 for r in self.results
            if r.status in (LabStatus.abnormal_low, LabStatus.abnormal_high)
        )
        self.has_critical = any(r.is_critical for r in self.results)
        return self


# ─────────────────────────────────────────────
# 2 — Medication
# ─────────────────────────────────────────────

class Medication(BaseModel):
    id:         str
    name_en:    str
    name_ar:    str
    dose:       str
    frequency:  str
    start_date: date
    end_date:   Optional[date] = None
    reason:     Optional[str]  = None

    @property
    def status(self) -> MedicationStatus:
        return MedicationStatus.active if self.end_date is None else MedicationStatus.stopped

    @property
    def display(self) -> str:
        status = "نشط" if self.status == MedicationStatus.active else f"انتهى {self.end_date}"
        return f"{self.name_ar} {self.dose} — {self.frequency} ({status})"


# ─────────────────────────────────────────────
# 3 — Symptom
# ─────────────────────────────────────────────

class Symptom(BaseModel):
    id:       str
    date:     date
    name_ar:  str
    name_en:  Optional[str] = None
    severity: int = Field(..., ge=1, le=5)
    duration: Optional[str] = None
    notes:    Optional[str] = None

    @property
    def severity_label(self) -> str:
        return {
            1: "خفيف",
            2: "خفيف-متوسط",
            3: "متوسط",
            4: "شديد",
            5: "شديد جداً",
        }[self.severity]


# ─────────────────────────────────────────────
# 4 — Family Condition
# ─────────────────────────────────────────────

class FamilyCondition(BaseModel):
    id:           str
    member:       FamilyMember
    condition_en: str
    condition_ar: str
    onset_age:    Optional[int] = None
    status:       str           = "active"

    def age_gap_message(self, patient_age: int) -> Optional[str]:
        if self.onset_age is None:
            return None
        gap = self.onset_age - patient_age
        if gap < 0:
            note = f"تجاوزت سن البداية بـ {abs(gap)} سنة"
        elif gap == 0:
            note = "نفس السن الحالي"
        else:
            note = f"فارق {gap} سنة"
        return (
            f"{self.member.ar} — {self.condition_ar} "
            f"(بدأت عمر {self.onset_age}) — عمرك {patient_age} ({note})"
        )


# ─────────────────────────────────────────────
# 5 — Previous Insight
# ─────────────────────────────────────────────

class PreviousInsight(BaseModel):
    id:         str
    type:       FindingType
    summary_ar: str
    created_at: datetime
    record_ids: list[str] = Field(default_factory=list)


# ─────────────────────────────────────────────
# 6 — Timeline Event (assembled by assembler.py)
# ─────────────────────────────────────────────

class TimelineEvent(BaseModel):
    date:         date
    type:         EventType
    id:           str
    title:        str
    summary:      str
    has_abnormal: bool = False
    metadata:     dict = Field(default_factory=dict)


# ─────────────────────────────────────────────
# 7 — Parameter Series (assembled by assembler.py)
# ─────────────────────────────────────────────

class SeriesPoint(BaseModel):
    date:      date
    value:     Optional[float]    = None
    status:    Optional[LabStatus] = None
    delta:     Optional[float]    = None
    event:     Optional[str]      = None
    record_id: Optional[str]      = None


class ParameterSeries(BaseModel):
    parameter_name:        str
    parameter_name_ar:     Optional[str]
    unit:                  str
    points:                list[SeriesPoint]
    trend:                 TrendDirection
    trend_summary_ar:      str
    consistently_abnormal: bool      = False
    record_ids:            list[str] = Field(default_factory=list)


# ─────────────────────────────────────────────
# 8 — Finding (output from llm_engine.py)
# ─────────────────────────────────────────────

class Finding(BaseModel):
    type:                FindingType
    summary_ar:          str
    severity:            Severity
    evidence_record_ids: list[str] = Field(default_factory=list)
    evidence_med_ids:    list[str] = Field(default_factory=list)
    evidence_family_ids: list[str] = Field(default_factory=list)
    evidence_symptom_ids: list[str] = Field(default_factory=list)
    evidence_insight_ids: list[str] = Field(default_factory=list)
    temporal_span:       Optional[str] = None

    @property
    def has_evidence(self) -> bool:
        return bool(
            self.evidence_record_ids
            or self.evidence_med_ids
            or self.evidence_family_ids
            or self.evidence_symptom_ids
            or self.evidence_insight_ids
        )


# ─────────────────────────────────────────────
# 9 — LLM Response (output from llm_engine.py)
# ─────────────────────────────────────────────

class LLMResponse(BaseModel):
    response_text:         str
    cited_record_ids:      list[str]       = Field(default_factory=list)
    cited_medication_ids:  list[str]       = Field(default_factory=list)
    cited_symptom_ids:     list[str]       = Field(default_factory=list)
    cited_family_ids:      list[str]       = Field(default_factory=list)
    cited_insight_ids:     list[str]       = Field(default_factory=list)
    findings:              list[Finding]   = Field(default_factory=list)
    is_valid:              bool            = False
    rejection_reason:      Optional[str]   = None
    retry_count:           int             = 0


# ─────────────────────────────────────────────
# 10 — User Profile
# ─────────────────────────────────────────────

class UserProfile(BaseModel):
    id:     str
    name:   str
    age:    int
    gender: str


# ─────────────────────────────────────────────
# 11 — Patient Context (everything together)
# ─────────────────────────────────────────────

class PatientContext(BaseModel):
    """
    Single object passed through the entire pipeline.
    database.py fills the raw data.
    assembler.py fills timeline + parameter_series.
    """
    user:              UserProfile
    lab_records:       list[LabRecord]        = Field(default_factory=list)
    medications:       list[Medication]       = Field(default_factory=list)
    symptoms:          list[Symptom]          = Field(default_factory=list)
    family_conditions: list[FamilyCondition]  = Field(default_factory=list)
    previous_insights: list[PreviousInsight]  = Field(default_factory=list)

    # Filled by assembler.py
    timeline:          list[TimelineEvent]    = Field(default_factory=list)
    parameter_series:  list[ParameterSeries]  = Field(default_factory=list)
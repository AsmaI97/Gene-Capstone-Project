"""
data_models.py
==============
All Pydantic schemas for Model 2 (RAG + Temporal Reasoning).

Five input types:
  1. LabRecord       — comes from Model 1 (teammate's output)
  2. Medication      — user's medications
  3. Symptom         — logged symptoms
  4. FamilyCondition — family health history
  5. PreviousInsight — past insights (to avoid repeating)

Two assembled types (built by assembler.py):
  6. TimelineEvent   — unified event on the timeline
  7. ParameterSeries — computed time-series per lab parameter

Two output types (produced by llm_engine.py):
  8. Finding         — a single insight with evidence
  9. LLMResponse     — full structured response from the LLM
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, model_validator


# ─────────────────────────────────────────────
# Enums
# ─────────────────────────────────────────────

class LabStatus(str, Enum):
    normal        = "normal"
    borderline    = "borderline"
    abnormal_low  = "abnormal_low"
    abnormal_high = "abnormal_high"

class EventType(str, Enum):
    lab        = "lab"
    medication = "medication"
    symptom    = "symptom"
    family     = "family"
    insight    = "insight"

class TrendDirection(str, Enum):
    rising           = "rising"
    falling          = "falling"
    stable           = "stable"
    insufficient_data = "insufficient_data"

class FindingType(str, Enum):
    trend               = "trend"
    temporal_correlation = "temporal_correlation"
    family_linkage      = "family_linkage"
    adherence_impact    = "adherence_impact"
    cross_domain        = "cross_domain"

class Severity(str, Enum):
    info     = "info"
    warning  = "warning"
    critical = "critical"

class MedicationStatus(str, Enum):
    active   = "active"
    stopped  = "stopped"

class FamilyMember(str, Enum):
    father               = "father"
    mother               = "mother"
    paternal_grandfather = "paternal_grandfather"
    paternal_grandmother = "paternal_grandmother"
    maternal_grandfather = "maternal_grandfather"
    maternal_grandmother = "maternal_grandmother"
    sibling              = "sibling"
    other                = "other"

    @property
    def ar(self) -> str:
        return {
            "father":               "الأب",
            "mother":               "الأم",
            "paternal_grandfather": "الجد (أب)",
            "paternal_grandmother": "الجدة (أب)",
            "maternal_grandfather": "الجد (أم)",
            "maternal_grandmother": "الجدة (أم)",
            "sibling":              "الأخ/الأخت",
            "other":                "أخرى",
        }[self.value]


# ─────────────────────────────────────────────
# Input Type 1 — Lab Record (from Model 1)
# ─────────────────────────────────────────────

class LabResult(BaseModel):
    """Single parameter inside a lab report."""
    parameter_name:    str
    parameter_name_ar: Optional[str] = None
    value:             float
    unit:              str
    reference_range_low:  float
    reference_range_high: float

    # Computed by Model 1 validator — we trust these
    status:        LabStatus
    deviation_pct: Optional[float] = None
    is_critical:   bool = False

    @model_validator(mode="after")
    def _infer_ar_name(self) -> LabResult:
        """Fill Arabic name from a small lookup if not provided."""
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
    id:              str
    lab_name:        str
    test_date:       date
    test_type:       str
    results:         list[LabResult]
    abnormal_count:  int = 0
    has_critical:    bool = False

    @model_validator(mode="after")
    def _compute_counts(self) -> LabRecord:
        self.abnormal_count = sum(
            1 for r in self.results
            if r.status in (LabStatus.abnormal_low, LabStatus.abnormal_high)
        )
        self.has_critical = any(r.is_critical for r in self.results)
        return self


# ─────────────────────────────────────────────
# Input Type 2 — Medication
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
        """Human-readable one-liner for timeline/prompt."""
        status = "نشط" if self.status == MedicationStatus.active else f"انتهى {self.end_date}"
        return f"{self.name_ar} {self.dose} — {self.frequency} ({status})"


# ─────────────────────────────────────────────
# Input Type 3 — Symptom
# ─────────────────────────────────────────────

class Symptom(BaseModel):
    id:       str
    date:     date
    name_ar:  str
    severity: int = Field(..., ge=1, le=5)
    duration: Optional[str] = None
    notes:    Optional[str] = None

    @property
    def severity_label(self) -> str:
        return {1: "خفيف", 2: "خفيف-متوسط", 3: "متوسط", 4: "شديد", 5: "شديد جداً"}[self.severity]


# ─────────────────────────────────────────────
# Input Type 4 — Family Condition
# ─────────────────────────────────────────────

class FamilyCondition(BaseModel):
    id:              str
    member:          FamilyMember
    condition_en:    str
    condition_ar:    str
    onset_age:       Optional[int]  = None
    status:          str            = "active"

    def age_gap_message(self, patient_age: int) -> Optional[str]:
        """
        Returns a prompt-ready string if patient age is close to onset age.
        e.g. "الأب أُصيب بالسكري عمر 45 — عمرك الحالي 42 (فارق 3 سنوات)"
        """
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
# Input Type 5 — Previous Insight
# ─────────────────────────────────────────────

class PreviousInsight(BaseModel):
    id:         str
    type:       FindingType
    summary_ar: str
    created_at: datetime
    record_ids: list[str] = Field(default_factory=list)


# ─────────────────────────────────────────────
# Assembled Type 6 — Timeline Event
# ─────────────────────────────────────────────

class TimelineEvent(BaseModel):
    """
    Unified event placed on the assembled timeline.
    Built by assembler.py — not a raw input.
    """
    date:       date
    type:       EventType
    id:         str
    title:      str
    summary:    str
    has_abnormal: bool = False
    metadata:   dict   = Field(default_factory=dict)


# ─────────────────────────────────────────────
# Assembled Type 7 — Parameter Series
# ─────────────────────────────────────────────

class SeriesPoint(BaseModel):
    """Single data point in a parameter's time series."""
    date:    date
    value:   Optional[float]  = None
    status:  Optional[LabStatus] = None
    delta:   Optional[float]  = None    # vs previous reading
    event:   Optional[str]    = None    # e.g. "Started Vitamin D supplement"
    record_id: Optional[str]  = None


class ParameterSeries(BaseModel):
    """
    Full time series for a single lab parameter across all reports.
    Built by assembler.py.
    """
    parameter_name:    str
    parameter_name_ar: Optional[str]
    unit:              str
    points:            list[SeriesPoint]
    trend:             TrendDirection
    trend_summary_ar:  str
    consistently_abnormal: bool = False
    record_ids:        list[str] = Field(default_factory=list)


# ─────────────────────────────────────────────
# Output Type 8 — Finding
# ─────────────────────────────────────────────

class Finding(BaseModel):
    """
    A single insight produced by the LLM.
    Every finding MUST have evidence — validated before returning to user.
    """
    type:          FindingType
    summary_ar:    str
    severity:      Severity
    evidence_record_ids:   list[str] = Field(default_factory=list)
    evidence_med_ids:      list[str] = Field(default_factory=list)
    evidence_family_ids:   list[str] = Field(default_factory=list)
    temporal_span:         Optional[str] = None

    @property
    def has_evidence(self) -> bool:
        return bool(
            self.evidence_record_ids
            or self.evidence_med_ids
            or self.evidence_family_ids
        )


# ─────────────────────────────────────────────
# Output Type 9 — LLM Response
# ─────────────────────────────────────────────

class LLMResponse(BaseModel):
    """
    Full structured response from the LLM.
    Validated by validator.py before reaching the user.
    """
    response_text:    str
    cited_record_ids: list[str]
    findings:         list[Finding]

    # Validation metadata (set by validator.py)
    is_valid:         bool = False
    rejection_reason: Optional[str] = None
    retry_count:      int  = 0


# ─────────────────────────────────────────────
# User Profile (needed by assembler for age context)
# ─────────────────────────────────────────────

class UserProfile(BaseModel):
    id:     str
    name:   str
    age:    int
    gender: str   # "male" | "female"


# ─────────────────────────────────────────────
# Full Patient Context (everything assembled together)
# ─────────────────────────────────────────────

class PatientContext(BaseModel):
    """
    Everything the assembler collects before building the prompt.
    Passed as a single object through the pipeline.
    """
    user:             UserProfile
    lab_records:      list[LabRecord]       = Field(default_factory=list)
    medications:      list[Medication]      = Field(default_factory=list)
    symptoms:         list[Symptom]         = Field(default_factory=list)
    family_conditions: list[FamilyCondition] = Field(default_factory=list)
    previous_insights: list[PreviousInsight] = Field(default_factory=list)

    # Filled by assembler.py
    timeline:         list[TimelineEvent]   = Field(default_factory=list)
    parameter_series: list[ParameterSeries] = Field(default_factory=list)
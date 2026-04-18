"""
schemas.py
==========
All Pydantic schemas for the Sehhati project.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, model_validator

from app.domain.models import (
    LabStatus,
    EventType,
    TrendDirection,
    FindingType,
    Severity,
    MedicationStatus,
    FamilyMember,
)


class LabResult(BaseModel):
    parameter_name: str
    parameter_name_ar: Optional[str] = None
    value: float
    unit: str
    reference_range_low: float
    reference_range_high: float
    status: LabStatus
    deviation_pct: Optional[float] = None
    is_critical: bool = False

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
    id: str
    lab_name: str
    test_date: date
    test_type: str
    results: list[LabResult]
    abnormal_count: int = 0
    has_critical: bool = False

    @model_validator(mode="after")
    def _compute_counts(self) -> LabRecord:
        self.abnormal_count = sum(
            1 for r in self.results
            if r.status in (LabStatus.abnormal_low, LabStatus.abnormal_high)
        )
        self.has_critical = any(r.is_critical for r in self.results)
        return self


class Medication(BaseModel):
    id: str
    name_en: str
    name_ar: str
    dose: str
    frequency: str
    start_date: date
    end_date: Optional[date] = None
    reason: Optional[str] = None

    @property
    def status(self) -> MedicationStatus:
        return MedicationStatus.active if self.end_date is None else MedicationStatus.stopped

    @property
    def display(self) -> str:
        status = "نشط" if self.status == MedicationStatus.active else f"انتهى {self.end_date}"
        return f"{self.name_ar} {self.dose} — {self.frequency} ({status})"


class Symptom(BaseModel):
    id: str
    date: date
    name_ar: str
    name_en: Optional[str] = None
    severity: int = Field(..., ge=1, le=5)
    duration: Optional[str] = None
    notes: Optional[str] = None

    @property
    def severity_label(self) -> str:
        return {
            1: "خفيف",
            2: "خفيف-متوسط",
            3: "متوسط",
            4: "شديد",
            5: "شديد جداً",
        }[self.severity]


class FamilyCondition(BaseModel):
    id: str
    member: FamilyMember
    condition_en: str
    condition_ar: str
    onset_age: Optional[int] = None
    status: str = "active"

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


class PreviousInsight(BaseModel):
    id: str
    type: FindingType
    summary_ar: str
    created_at: datetime
    record_ids: list[str] = Field(default_factory=list)


class TimelineEvent(BaseModel):
    date: date
    type: EventType
    id: str
    title: str
    summary: str
    has_abnormal: bool = False
    metadata: dict = Field(default_factory=dict)


class SeriesPoint(BaseModel):
    date: date
    value: Optional[float] = None
    status: Optional[LabStatus] = None
    delta: Optional[float] = None
    event: Optional[str] = None
    record_id: Optional[str] = None


class ParameterSeries(BaseModel):
    parameter_name: str
    parameter_name_ar: Optional[str]
    unit: str
    points: list[SeriesPoint]
    trend: TrendDirection
    trend_summary_ar: str
    consistently_abnormal: bool = False
    record_ids: list[str] = Field(default_factory=list)


class Finding(BaseModel):
    type: FindingType
    summary_ar: str
    severity: Severity
    evidence_record_ids: list[str] = Field(default_factory=list)
    evidence_med_ids: list[str] = Field(default_factory=list)
    evidence_family_ids: list[str] = Field(default_factory=list)
    evidence_symptom_ids: list[str] = Field(default_factory=list)
    evidence_insight_ids: list[str] = Field(default_factory=list)
    temporal_span: Optional[str] = None

    @property
    def has_evidence(self) -> bool:
        return bool(
            self.evidence_record_ids
            or self.evidence_med_ids
            or self.evidence_family_ids
            or self.evidence_symptom_ids
            or self.evidence_insight_ids
        )


class LLMResponse(BaseModel):
    response_text: str
    cited_record_ids: list[str] = Field(default_factory=list)
    cited_medication_ids: list[str] = Field(default_factory=list)
    cited_symptom_ids: list[str] = Field(default_factory=list)
    cited_family_ids: list[str] = Field(default_factory=list)
    cited_insight_ids: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    is_valid: bool = False
    rejection_reason: Optional[str] = None
    retry_count: int = 0


class UserProfile(BaseModel):
    id: str
    name: str
    age: int
    gender: str


class PatientContext(BaseModel):
    user: UserProfile
    lab_records: list[LabRecord] = Field(default_factory=list)
    medications: list[Medication] = Field(default_factory=list)
    symptoms: list[Symptom] = Field(default_factory=list)
    family_conditions: list[FamilyCondition] = Field(default_factory=list)
    previous_insights: list[PreviousInsight] = Field(default_factory=list)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    parameter_series: list[ParameterSeries] = Field(default_factory=list)


class DoctorReportPatientInfo(BaseModel):
    name: str
    age: Optional[int] = None
    gender: Optional[str] = None
    generated_at: str


class DoctorReportConditionItem(BaseModel):
    name: str
    status: Optional[str] = None
    diagnosed_date: Optional[str] = None


class DoctorReportMedicationItem(BaseModel):
    name_ar: str
    name_en: Optional[str] = None
    dosage: Optional[str] = None
    frequency: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    is_active: bool = True


class DoctorReportLabResultItem(BaseModel):
    parameter_name: str
    value: Optional[float] = None
    unit: Optional[str] = None
    status: Optional[str] = None
    reference_range: Optional[str] = None


class DoctorReportLabRecordItem(BaseModel):
    date: Optional[str] = None
    test_type: Optional[str] = None
    lab_name: Optional[str] = None
    abnormal_count: int = 0
    results: list[DoctorReportLabResultItem] = Field(default_factory=list)


class DoctorReportFamilyHistoryItem(BaseModel):
    relationship: str
    condition_name: str
    age_of_onset: Optional[int] = None
    status: Optional[str] = None


class DoctorReportInsightItem(BaseModel):
    text_ar: str
    severity: Optional[str] = None


class DoctorReportPayload(BaseModel):
    patient: DoctorReportPatientInfo
    conditions: list[DoctorReportConditionItem] = Field(default_factory=list)
    medications: list[DoctorReportMedicationItem] = Field(default_factory=list)
    recent_labs: list[DoctorReportLabRecordItem] = Field(default_factory=list)
    family_history: list[DoctorReportFamilyHistoryItem] = Field(default_factory=list)
    insights: list[DoctorReportInsightItem] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)

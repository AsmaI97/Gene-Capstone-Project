from pydantic import BaseModel, Field
from typing import List, Optional


class PatientInfo(BaseModel):
    name: str
    age: Optional[int] = None
    gender: Optional[str] = None
    generated_at: str


class ConditionItem(BaseModel):
    name: str
    status: Optional[str] = None
    diagnosed_date: Optional[str] = None


class MedicationItem(BaseModel):
    name_ar: str
    name_en: Optional[str] = None
    dosage: Optional[str] = None
    frequency: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    is_active: bool = True


class LabResultItem(BaseModel):
    parameter_name: str
    value: Optional[float] = None
    unit: Optional[str] = None
    status: Optional[str] = None
    reference_range: Optional[str] = None


class LabRecordItem(BaseModel):
    date: Optional[str] = None
    test_type: Optional[str] = None
    lab_name: Optional[str] = None
    abnormal_count: int = 0
    results: List[LabResultItem] = Field(default_factory=list)


class FamilyHistoryItem(BaseModel):
    relationship: str
    condition_name: str
    age_of_onset: Optional[int] = None
    status: Optional[str] = None


class InsightItem(BaseModel):
    text_ar: str
    severity: Optional[str] = None


class DoctorReportPayload(BaseModel):
    patient: PatientInfo
    conditions: List[ConditionItem] = Field(default_factory=list)
    medications: List[MedicationItem] = Field(default_factory=list)
    recent_labs: List[LabRecordItem] = Field(default_factory=list)
    family_history: List[FamilyHistoryItem] = Field(default_factory=list)
    insights: List[InsightItem] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
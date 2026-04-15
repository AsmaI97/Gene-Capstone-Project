from enum import Enum

from pydantic import BaseModel, Field


# --- Image upload DTOs (existing) ---


class ImageUploadResponse(BaseModel):
    filename: str = Field(description="Sanitized filename as stored")
    original_filename: str = Field(description="Original uploaded filename")
    content_type: str = Field(description="MIME type of the uploaded image")
    size_bytes: int = Field(description="File size in bytes")
    upload_id: str = Field(description="Unique identifier for this upload")


class AnalyzeErrorResponse(BaseModel):
    detail: str = Field(description="Error description")


# --- Lab report extraction DTOs ---


class ResultFlag(str, Enum):
    normal = "normal"
    high = "high"
    low = "low"
    critical_high = "critical_high"
    critical_low = "critical_low"
    abnormal = "abnormal"


class TestResult(BaseModel):
    test_name: str = Field(description="Name of the test, e.g. 'Hemoglobin'")
    value: str | None = Field(None, description="Result value exactly as printed on the report")
    unit: str | None = Field(None, description="Unit of measurement, e.g. 'g/dL'")
    reference_range: str | None = Field(
        None, description="Reference range as printed, e.g. '12.0-16.0'"
    )
    flag: ResultFlag | None = Field(
        None, description="Whether the result is normal, high, low, or critical"
    )


class TestPanel(BaseModel):
    panel_name: str = Field(
        description="Panel or section name, e.g. 'Complete Blood Count'"
    )
    tests: list[TestResult] = Field(description="All test results in this panel")


class PatientInfo(BaseModel):
    name: str | None = Field(None, description="Patient full name")
    patient_id: str | None = Field(None, description="Patient ID or MRN")
    date_of_birth: str | None = Field(None, description="Date of birth as printed")
    gender: str | None = Field(None, description="Gender as printed")
    age: str | None = Field(None, description="Age as printed, e.g. '35 years'")


class ReportMetadata(BaseModel):
    report_date: str | None = Field(None, description="Date the report was issued")
    lab_name: str | None = Field(None, description="Name of the laboratory")
    ordering_physician: str | None = Field(None, description="Ordering physician name")
    specimen_type: str | None = Field(
        None, description="Specimen type, e.g. 'Blood', 'Urine'"
    )
    collection_date: str | None = Field(None, description="Date specimen was collected")
    accession_number: str | None = Field(
        None, description="Lab accession or sample number"
    )


class LabReportData(BaseModel):
    patient: PatientInfo = Field(description="Patient demographics")
    metadata: ReportMetadata = Field(description="Report metadata")
    panels: list[TestPanel] = Field(
        description="All test panels extracted from the report"
    )
    notes: str | None = Field(
        None, description="Additional comments or footnotes on the report"
    )


class AnalyzeResponse(BaseModel):
    upload_id: str = Field(description="Unique identifier for the uploaded image")
    original_filename: str = Field(description="Original uploaded filename")
    lab_report: LabReportData = Field(description="Extracted lab report data")

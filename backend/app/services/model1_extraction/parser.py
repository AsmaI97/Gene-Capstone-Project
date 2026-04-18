"""
File: parser.py
Purpose: Parse and normalize raw VLM JSON output into typed extraction objects.
Used by: `services/model1_extraction/vlm_engine.py`.
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

from backend.app.services.model1_extraction.exceptions import ExtractionResponseParseError


class ResultFlag(str, Enum):
    normal = "normal"
    high = "high"
    low = "low"
    critical_high = "critical_high"
    critical_low = "critical_low"
    abnormal = "abnormal"


class TestResult(BaseModel):
    test_name: str = Field(description="Name of the test, e.g. 'Hemoglobin'")
    value: str | None = Field(
        None, description="Result value exactly as printed on the report"
    )
    unit: str | None = Field(None, description="Unit of measurement, e.g. 'g/dL'")
    reference_range: str | None = Field(
        None, description="Reference range as printed, e.g. '12.0-16.0'"
    )
    flag: ResultFlag | None = Field(
        None,
        description="Whether the result is normal, high, low, or critical",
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
    specimen_type: str | None = Field(None, description="Specimen type")
    collection_date: str | None = Field(None, description="Date specimen was collected")
    accession_number: str | None = Field(None, description="Lab accession or sample number")


class LabReportData(BaseModel):
    patient: PatientInfo = Field(description="Patient demographics")
    metadata: ReportMetadata = Field(description="Report metadata")
    panels: list[TestPanel] = Field(description="All test panels extracted from the report")
    notes: str | None = Field(None, description="Additional comments or footnotes on the report")


def parse_vlm_json(raw: str | dict[str, Any]) -> LabReportData:
    """
    Parse VLM JSON output into the intermediate LabReportData structure.
    """
    try:
        if isinstance(raw, str):
            data = json.loads(raw)
        else:
            data = raw
        return LabReportData.model_validate(data)
    except Exception as e:  # noqa: BLE001 - we want to capture the raw parsing error
        raise ExtractionResponseParseError(
            f"Failed to parse/validate VLM JSON output: {e}"
        ) from e


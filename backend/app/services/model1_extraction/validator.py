"""
File: validator.py
Purpose: Validate and convert parsed extraction results into canonical lab records.
Used by: `services/model1_extraction/vlm_engine.py` before database persistence.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Iterable
from uuid import uuid4

from backend.app.domain.models import LabStatus
from backend.app.domain.schemas import LabRecord, LabResult
from backend.app.services.model1_extraction.exceptions import ExtractionValidationError
from backend.app.services.model1_extraction.parser import (
    LabReportData,
    ResultFlag,
)


_NUM_RE = re.compile(r"[-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?")
_ARABIC_NUM_TRANSLATION = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")

# A "nice enough" set of date formats for typical lab reports.
_DATE_FORMATS: list[str] = [
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
    "%m-%d-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d %Y",
    "%B %d %Y",
]


def _parse_date_maybe(raw: str | None) -> date | None:
    if not raw:
        return None

    s = raw.strip()
    if not s:
        return None

    # If there's a time portion, keep only the date portion.
    if " " in s:
        s = s.split(" ", 1)[0]

    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue

    # Last resort: try iso format.
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _parse_numeric_maybe(raw: str | None) -> float | None:
    if raw is None:
        return None

    s = raw.translate(_ARABIC_NUM_TRANSLATION).strip()
    if not s:
        return None

    # Normalize common decimal comma formats.
    if "," in s and "." not in s:
        # If it's something like "12,3" treat it as decimal comma.
        if re.match(r"^\s*[-+]?\d+,\d+\s*$", s):
            s = s.replace(",", ".")
        else:
            # Otherwise strip commas as thousand separators.
            s = s.replace(",", "")

    # Remove surrounding markers like parentheses "(H)".
    m = _NUM_RE.search(s)
    if not m:
        return None

    try:
        return float(m.group(0))
    except ValueError:
        return None


def _normalize_unit(raw: str | None) -> str:
    if raw is None:
        return ""
    s = raw.strip()
    if not s:
        return ""

    # Normalize common OCR noise and spacing.
    s = s.replace("µ", "u").replace("μ", "u")
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\s*\^\s*", "^", s)
    s = s.strip(" *;,:|")

    canonical_map = {
        "mg/dl": "mg/dL",
        "g/dl": "g/dL",
        "mmol/l": "mmol/L",
        "miu/l": "mIU/L",
        "iu/l": "IU/L",
        "u/l": "U/L",
        "ng/ml": "ng/mL",
        "pg/ml": "pg/mL",
    }
    return canonical_map.get(s.lower(), s)


def _parse_reference_range_maybe(raw: str | None) -> tuple[float, float] | None:
    """
    Return (low, high) as floats.

    The backend schema requires two floats, so inequality ranges are represented
    using a very large/small sentinel range (finite numbers, not +/-inf).
    """
    if not raw:
        return None

    s = raw.translate(_ARABIC_NUM_TRANSLATION).strip()
    if not s:
        return None

    # Normalize dashes and whitespace.
    s = s.replace("–", "-").replace("—", "-")
    s = re.sub(r"\s+", " ", s)

    # Handle "< x" or "<= x" anywhere in the text as (-sentinel, x].
    m = re.search(r"(<=|<)\s*([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)", s)
    if m:
        high = float(m.group(2))
        return -1e308, high

    # Handle "> x" or ">= x" anywhere in the text as [x, +sentinel).
    m = re.search(r"(>=|>)\s*([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)", s)
    if m:
        low = float(m.group(2))
        return low, 1e308

    # Handle explicit "a-b" ranges.
    m = re.search(
        r"([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)\s*-\s*"
        r"([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)",
        s,
    )
    if m:
        try:
            return float(m.group(1)), float(m.group(2))
        except ValueError:
            return None

    return None


def _parse_deviation_pct_maybe(
    value: float,
    status: LabStatus,
    ref_low: float,
    ref_high: float,
) -> float | None:
    # Deviation pct is optional; only compute when ref bounds are meaningful.
    if not math.isfinite(ref_low) or not math.isfinite(ref_high):
        return None

    if status == LabStatus.abnormal_low:
        if ref_low == 0:
            return None
        return round(((ref_low - value) / abs(ref_low)) * 100.0, 2)

    if status == LabStatus.abnormal_high:
        if ref_high == 0:
            return None
        return round(((value - ref_high) / abs(ref_high)) * 100.0, 2)

    return None


def _status_and_critical_from_flag(
    flag: ResultFlag | None,
    value: float,
    ref_low: float,
    ref_high: float,
) -> tuple[LabStatus, bool]:
    # Numeric range should be the source of truth when available, even if the
    # model's directional flag is noisy (e.g., "high" while value is in-range).
    if value < ref_low:
        status = LabStatus.abnormal_low
    elif value > ref_high:
        status = LabStatus.abnormal_high
    else:
        status = LabStatus.normal

    # Keep criticality from explicit critical flags; do not infer criticality
    # from directional mismatch.
    is_critical = flag in {ResultFlag.critical_high, ResultFlag.critical_low}
    return status, is_critical


def convert_lab_report_data_to_lab_records(
    lab_report: LabReportData,
) -> list[LabRecord]:
    """
    Convert intermediate VLM LabReportData into backend LabRecord/LabResult models.

    Assumption (per your instruction): `panel = record type`, so we store each
    VLM `panel_name` into `LabRecord.test_type`.
    """
    lab_name = (lab_report.metadata.lab_name or "Unknown").strip()

    # Prefer report_date; fallback to collection_date.
    test_date = _parse_date_maybe(lab_report.metadata.report_date) or _parse_date_maybe(
        lab_report.metadata.collection_date
    )
    if test_date is None:
        raise ExtractionValidationError(
            "Cannot parse report date from metadata.report_date/collection_date"
        )

    records: list[LabRecord] = []

    for panel in lab_report.panels:
        panel_name = (panel.panel_name or "Other Tests").strip()
        out_results: list[LabResult] = []

        for t in panel.tests:
            # We can only store numeric values in the backend right now, because
            # the downstream pipeline does numeric time-series math.
            value = _parse_numeric_maybe(t.value)
            unit = _normalize_unit(t.unit)
            ref_range = _parse_reference_range_maybe(t.reference_range)
            if value is None or not unit or ref_range is None:
                continue

            ref_low, ref_high = ref_range
            status, is_critical = _status_and_critical_from_flag(
                flag=t.flag,
                value=value,
                ref_low=ref_low,
                ref_high=ref_high,
            )

            deviation_pct = _parse_deviation_pct_maybe(
                value=value,
                status=status,
                ref_low=ref_low,
                ref_high=ref_high,
            )

            out_results.append(
                LabResult(
                    parameter_name=t.test_name,
                    # Let LabResult's validator infer Arabic name when possible.
                    parameter_name_ar=None,
                    value=value,
                    unit=unit,
                    reference_range_low=ref_low,
                    reference_range_high=ref_high,
                    status=status,
                    deviation_pct=deviation_pct,
                    is_critical=is_critical,
                )
            )

        if not out_results:
            continue

        records.append(
            LabRecord(
                id=uuid4().hex,
                lab_name=lab_name,
                test_date=test_date,
                test_type=panel_name,
                results=out_results,
            )
        )

    return records


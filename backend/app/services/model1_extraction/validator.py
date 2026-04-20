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

from app.domain.models import LabStatus
from app.domain.schemas import LabRecord, LabResult
from app.services.model1_extraction.exceptions import ExtractionValidationError
from app.services.model1_extraction.parser import (
    LabReportData,
    ResultFlag,
)

_NUM_RE = re.compile(r"[-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?")

# Arabic-Indic and Eastern Arabic-Indic digits → ASCII (common on Gulf lab PDFs).
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _normalize_digits(s: str) -> str:
    return s.translate(_AR_DIGITS)


# A "nice enough" set of date formats for typical lab reports.
_DATE_FORMATS: list[str] = [
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
    "%m-%d-%Y",
    "%d.%m.%Y",
    "%Y.%m.%d",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d %Y",
    "%B %d %Y",
]

_ISO_DATE_RE = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})")


def _parse_date_maybe(raw: str | None) -> date | None:
    if not raw:
        return None

    s = _normalize_digits(raw.strip())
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
        pass

    m = _ISO_DATE_RE.search(s)
    if m:
        try:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return date(y, mo, d)
        except ValueError:
            return None
    return None


def _parse_numeric_maybe(raw: str | None) -> float | None:
    if raw is None:
        return None

    s = _normalize_digits(raw.strip())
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


def _parse_reference_range_maybe(raw: str | None) -> tuple[float, float] | None:
    """
    Return (low, high) as floats.

    The backend schema requires two floats, so inequality ranges are represented
    using a very large/small sentinel range (finite numbers, not +/-inf).
    """
    if not raw:
        return None

    s = _normalize_digits(raw.strip())
    for ch in ("\xa0", "\u2007", "\u202f"):
        s = s.replace(ch, " ")
    if not s:
        return None

    # Normalize dashes (en/em/minus and Arabic math tah) and whitespace.
    for ch in (
        "\u2010",
        "\u2011",
        "\u2012",
        "\u2013",
        "\u2014",
        "\u2212",
        "\u00ad",
        "\ufe58",
        "\ufe63",
        "\uff0d",
    ):
        s = s.replace(ch, "-")
    s = s.replace("–", "-").replace("—", "-")
    s = re.sub(r"\s+", " ", s)

    # Handle "a-b"
    m = re.search(
        r"([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)\s*-\s*"
        r"([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)",
        s,
    )
    if m:
        try:
            lo, hi = float(m.group(1)), float(m.group(2))
            return min(lo, hi), max(lo, hi)
        except ValueError:
            return None

    # Handle "< x" or "<= x" as (-sentinel, x]
    m = re.search(r"^(<=|<)\s*([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)", s)
    if m:
        high = float(m.group(2))
        return -1e308, high

    # Handle "> x" or ">= x" as [x, +sentinel)
    m = re.search(r"^(>=|>)\s*([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)", s)
    if m:
        low = float(m.group(2))
        return low, 1e308

    # Some reports include text like "Normal: 12-16". Best effort: find the first range.
    m = re.search(
        r"([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)\s*-\s*"
        r"([-+]?(?:\d+\.\d+|\d+|\.\d+)(?:[eE][-+]?\d+)?)",
        s,
    )
    if m:
        try:
            lo, hi = float(m.group(1)), float(m.group(2))
            return min(lo, hi), max(lo, hi)
        except ValueError:
            return None

    return None


def _reconcile_status_with_numeric_bounds(
    value: float,
    ref_low: float,
    ref_high: float,
    status: LabStatus,
    is_critical: bool,
) -> tuple[LabStatus, bool]:
    """
    Align stored status with the numeric value vs reference bounds when the VLM
    flag disagrees (e.g. marks 'high' with no H/↑ on the report, or omits flags).
    """
    if not math.isfinite(ref_low) or not math.isfinite(ref_high):
        return status, is_critical

    below = value < ref_low
    above = value > ref_high
    inside = (not below) and (not above)

    if inside:
        if status in (LabStatus.abnormal_low, LabStatus.abnormal_high):
            return LabStatus.normal, False
        if is_critical:
            return LabStatus.normal, False
        return status, is_critical

    if status == LabStatus.normal:
        if below:
            return LabStatus.abnormal_low, False
        if above:
            return LabStatus.abnormal_high, False

    if status == LabStatus.abnormal_low and above:
        return LabStatus.abnormal_high, is_critical
    if status == LabStatus.abnormal_high and below:
        return LabStatus.abnormal_low, is_critical

    return status, is_critical


# Above this magnitude, bounds come from open-ended inequality parsing (sentinels).
_RANGE_SENTINEL_MAG = 1e200


def _looks_like_two_sided_clinical_range(ref_low: float, ref_high: float) -> bool:
    """
    True for ordinary lab intervals like 50–200, 0.5–5.0.

    Open-ended refs use huge sentinels (±1e308); those must keep flag-assisted logic.
    """
    if not (math.isfinite(ref_low) and math.isfinite(ref_high)):
        return False
    if abs(ref_low) >= _RANGE_SENTINEL_MAG or abs(ref_high) >= _RANGE_SENTINEL_MAG:
        return False
    if ref_low >= ref_high:
        return False
    return True


def _status_from_two_sided_numeric_range(
    value: float,
    lo: float,
    hi: float,
    flag: ResultFlag | None,
) -> tuple[LabStatus, bool]:
    """
    Authoritative status from value vs bounds only (ignores VLM high/low/normal flags).

    Critical flags are preserved only when the value is outside the interval on that side.
    """
    if lo <= value <= hi:
        return LabStatus.normal, False
    if value < lo:
        cr = flag == ResultFlag.critical_low
        return LabStatus.abnormal_low, cr
    cr = flag == ResultFlag.critical_high
    return LabStatus.abnormal_high, cr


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
    if flag is None:
        # If we don't know the flag, infer using the numeric range.
        if value < ref_low:
            st, cr = LabStatus.abnormal_low, False
        elif value > ref_high:
            st, cr = LabStatus.abnormal_high, False
        else:
            st, cr = LabStatus.normal, False
        return _reconcile_status_with_numeric_bounds(
            value, ref_low, ref_high, st, cr
        )

    if flag == ResultFlag.normal:
        st, cr = LabStatus.normal, False
    elif flag == ResultFlag.high:
        st, cr = LabStatus.abnormal_high, False
    elif flag == ResultFlag.low:
        st, cr = LabStatus.abnormal_low, False
    elif flag == ResultFlag.critical_high:
        st, cr = LabStatus.abnormal_high, True
    elif flag == ResultFlag.critical_low:
        st, cr = LabStatus.abnormal_low, True
    elif flag == ResultFlag.abnormal:
        # "abnormal" is directionless in VLM output; use numeric bounds to infer direction.
        if value < ref_low:
            st, cr = LabStatus.abnormal_low, False
        elif value > ref_high:
            st, cr = LabStatus.abnormal_high, False
        else:
            st, cr = LabStatus.normal, False
    else:
        raise ExtractionValidationError(f"Unhandled ResultFlag: {flag}")

    return _reconcile_status_with_numeric_bounds(value, ref_low, ref_high, st, cr)


def convert_lab_report_data_to_lab_records(
    lab_report: LabReportData,
) -> list[LabRecord]:
    """
    Convert intermediate VLM LabReportData into backend LabRecord/LabResult models.

    Assumption (per your instruction): `panel = record type`, so we store each
    VLM `panel_name` into `LabRecord.test_type`.

    Report date must come from VLM ``metadata.report_date`` or ``collection_date`` (parseable).
    There is no silent default to "today".
    """
    lab_name = (lab_report.metadata.lab_name or "Unknown").strip()

    test_date = _parse_date_maybe(lab_report.metadata.report_date) or _parse_date_maybe(
        lab_report.metadata.collection_date
    )
    if test_date is None:
        raise ExtractionValidationError(
            "تعذّر قراءة تاريخ التقرير أو السحب من الصورة. قد تكون المنطقة مموّهة أو غير واضحة؛ "
            "جرّب مسحاً أعلى دقة أو تحقق من إعدادات الخصوصية للرأس. "
            "(Cannot parse report/collection date from extracted metadata; ensure the date is visible in the scan — header masking keeps the center band clear for dates.)"
        )

    records: list[LabRecord] = []

    for panel in lab_report.panels:
        panel_name = (panel.panel_name or "Other Tests").strip()
        out_results: list[LabResult] = []

        for t in panel.tests:
            # We can only store numeric values in the backend right now, because
            # the downstream pipeline does numeric time-series math.
            value = _parse_numeric_maybe(t.value)
            unit = (t.unit or "").strip()
            ref_range = _parse_reference_range_maybe(t.reference_range)
            if value is None or not unit or ref_range is None:
                continue

            ref_low, ref_high = ref_range
            # Defensive: canonical low <= high (some PDFs / VLM order flips bounds).
            if ref_low > ref_high:
                ref_low, ref_high = ref_high, ref_low
            if _looks_like_two_sided_clinical_range(ref_low, ref_high):
                # Numeric range wins: VLM often marks "high" from layout/Arabic text while value is in-range.
                status, is_critical = _status_from_two_sided_numeric_range(
                    value, ref_low, ref_high, t.flag
                )
            else:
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


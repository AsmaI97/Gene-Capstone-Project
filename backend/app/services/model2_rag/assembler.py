"""
assembler.py
============
Takes a PatientContext and builds two things:
  1. timeline         — all health events sorted chronologically
  2. parameter_series — per-lab-parameter time series with deltas + trend
"""

from __future__ import annotations

from datetime import date
from collections import defaultdict
from backend.app.models.schemas import (
    PatientContext,
    TimelineEvent, EventType,
    ParameterSeries, SeriesPoint, TrendDirection,
)
from backend.app.models.schemas import LabStatus


# ─────────────────────────────────────────────
# Main entry point
# ─────────────────────────────────────────────

def assemble(context: PatientContext) -> PatientContext:
    """
    Fills context.timeline and context.parameter_series.
    Returns the same context object (mutated in place).
    """
    context.timeline         = _build_timeline(context)
    context.parameter_series = _build_parameter_series(context)
    return context


# ─────────────────────────────────────────────
# Step 1 — Build Timeline
# ─────────────────────────────────────────────

def _build_timeline(context: PatientContext) -> list[TimelineEvent]:
    events: list[TimelineEvent] = []

    # Lab records
    for rec in context.lab_records:
        abnormal_params = [
            r.parameter_name_ar or r.parameter_name
            for r in rec.results
            if r.status.value in ("abnormal_low", "abnormal_high")
        ]
        summary = (
            "قيم غير طبيعية: " + " · ".join(abnormal_params)
            if abnormal_params
            else "كل القيم طبيعية"
        )
        events.append(TimelineEvent(
            date=rec.test_date,
            type=EventType.lab,
            id=rec.id,
            title=f"{rec.test_type} — {rec.lab_name}",
            summary=summary,
            has_abnormal=rec.abnormal_count > 0,
            metadata={"abnormal_count": rec.abnormal_count},
        ))

    # Medications
    for med in context.medications:
        events.append(TimelineEvent(
            date=med.start_date,
            type=EventType.medication,
            id=med.id,
            title=f"بدأ {med.name_ar} {med.dose}",
            summary=med.display,
            has_abnormal=False,
            metadata={"reason": med.reason},
        ))
        if med.end_date:
            events.append(TimelineEvent(
                date=med.end_date,
                type=EventType.medication,
                id=f"{med.id}_end",
                title=f"انتهى {med.name_ar}",
                summary=f"توقف {med.name_ar} {med.dose}",
                has_abnormal=False,
                metadata={"reason": med.end_reason if hasattr(med, 'end_reason') else None},
            ))

    # Symptoms
    for sym in context.symptoms:
        events.append(TimelineEvent(
            date=sym.date,
            type=EventType.symptom,
            id=sym.id,
            title=sym.name_ar,
            summary=f"{sym.name_ar} — شدة {sym.severity_label}",
            has_abnormal=False,
            metadata={"severity": sym.severity, "duration": sym.duration},
        ))

    # Family conditions — no date, placed at beginning
    for fam in context.family_conditions:
        age_msg = fam.age_gap_message(context.user.age)
        events.append(TimelineEvent(
            date=date(1900, 1, 1),  # sentinel — sorts to top
            type=EventType.family,
            id=fam.id,
            title=f"{fam.member.ar} — {fam.condition_ar}",
            summary=age_msg or f"{fam.member.ar}: {fam.condition_ar}",
            has_abnormal=False,
            metadata={"onset_age": fam.onset_age, "member": fam.member.value},
        ))

    # Insights — keep them on actual creation date in timeline
    for ins in context.previous_insights:
        title = ins.summary_ar[:80] + ("..." if len(ins.summary_ar) > 80 else "")
        events.append(TimelineEvent(
            date=ins.created_at.date(),
            type=EventType.insight,
            id=ins.id,
            title=title,
            summary=ins.summary_ar,
            has_abnormal=False,
            metadata={"finding_type": ins.type.value, "record_ids": ins.record_ids},
        ))

    # Sort: family first (1900), then chronological
    events.sort(key=lambda e: e.date)
    return events


# ─────────────────────────────────────────────
# Step 2 — Build Parameter Series
# ─────────────────────────────────────────────

def _build_parameter_series(context: PatientContext) -> list[ParameterSeries]:
    # Group all readings by parameter name
    readings: dict[str, list[tuple[date, float, LabStatus, str, str | None]]] = defaultdict(list)
    # key: parameter_name_en
    # value: list of (date, value, status, record_id, unit)

    param_meta: dict[str, dict] = {}  # stores unit + ar name per parameter

    for rec in context.lab_records:
        for result in rec.results:
            key = result.parameter_name
            readings[key].append((
                rec.test_date,
                result.value,
                result.status,
                rec.id,
                result.unit,
            ))
            if key not in param_meta:
                param_meta[key] = {
                    "unit": result.unit,
                    "ar": result.parameter_name_ar,
                }

    series_list: list[ParameterSeries] = []

    for param_name, raw_points in readings.items():
        # Sort by date
        raw_points.sort(key=lambda x: x[0])

        # Build SeriesPoints with deltas
        points: list[SeriesPoint] = []
        for i, (dt, val, status, rec_id, unit) in enumerate(raw_points):
            prev_val = raw_points[i - 1][1] if i > 0 else None
            delta = round(val - prev_val, 2) if prev_val is not None else None

            points.append(SeriesPoint(
                date=dt,
                value=val,
                status=status,
                delta=delta,
                record_id=rec_id,
            ))

        # Overlay medication events on the series
        for med in context.medications:
            points.append(SeriesPoint(
                date=med.start_date,
                value=None,
                delta=None,
                event=f"بدأ {med.name_ar} {med.dose}",
                record_id=None,
            ))

        # Re-sort after adding medication events
        points.sort(key=lambda p: p.date)

        # Compute trend
        trend, summary = _compute_trend(param_name, param_meta[param_name]["ar"], raw_points, param_meta[param_name]["unit"])

        # Check if consistently abnormal
        consistently_abnormal = all(
            p.status in (LabStatus.abnormal_low, LabStatus.abnormal_high)
            for p in points
            if p.value is not None and p.status is not None
        )

        series_list.append(ParameterSeries(
            parameter_name=param_name,
            parameter_name_ar=param_meta[param_name]["ar"],
            unit=param_meta[param_name]["unit"],
            points=points,
            trend=trend,
            trend_summary_ar=summary,
            consistently_abnormal=consistently_abnormal,
            record_ids = list({p.record_id for p in points if p.record_id}),
            latest_value=raw_points[-1][1] if raw_points else None,
        ))

    return series_list


# ─────────────────────────────────────────────
# Step 3 — Compute Trend
# ─────────────────────────────────────────────

def _compute_trend(
    param_name: str,
    param_name_ar: str | None,
    raw_points: list[tuple],
    unit: str,
) -> tuple[TrendDirection, str]:
    """
    Returns (TrendDirection, Arabic summary string).
    """
    values_only = [p[1] for p in raw_points]  # just the numeric values

    if len(values_only) < 2:
        return (
            TrendDirection.insufficient_data,
            f"قراءة واحدة فقط لـ {param_name} — لا يمكن تحديد الاتجاه",
        )

    first = values_only[0]
    last  = values_only[-1]
    diff  = last - first

    # Compute all deltas
    deltas = [values_only[i] - values_only[i-1] for i in range(1, len(values_only))]

    all_falling = all(d < 0 for d in deltas)
    all_rising  = all(d > 0 for d in deltas)
    pct_change  = abs(diff / first * 100) if first != 0 else 0

    ar_name = param_name_ar or param_name # fallback

    if pct_change < 5:
        trend   = TrendDirection.stable
        summary = f"{ar_name} ثابت نسبياً ({first} → {last} {unit})"

    elif all_falling:
        trend   = TrendDirection.falling
        months  = _months_between(raw_points[0][0], raw_points[-1][0])
        summary = (
            f"{ar_name} في انخفاض مستمر: "
            f"من {first} إلى {last} {unit} "
            f"خلال {months} شهراً"
        )

    elif all_rising:
        trend   = TrendDirection.rising
        months  = _months_between(raw_points[0][0], raw_points[-1][0])
        summary = (
            f"{ar_name} في ارتفاع مستمر: "
            f"من {first} إلى {last} {unit} "
            f"خلال {months} شهراً"
        )

    elif diff < 0:
        trend   = TrendDirection.falling
        summary = f"{ar_name} يميل للانخفاض: من {first} إلى {last} {unit}"

    else:
        trend   = TrendDirection.rising
        summary = f"{ar_name} يميل للارتفاع: من {first} إلى {last} {unit}"

    return trend, summary


def _months_between(d1: date, d2: date) -> int:
    return (d2.year - d1.year) * 12 + (d2.month - d1.month)
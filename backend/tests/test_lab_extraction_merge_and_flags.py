"""Tests for multi-page lab merge and numeric flag reconciliation."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.domain.models import LabStatus
import app.services.model1_extraction.parser as lab_parser
from app.services.model1_extraction.parser import merge_lab_report_data_pages
from app.services.model1_extraction.validator import (
    _parse_reference_range_maybe,
    _status_and_critical_from_flag,
    convert_lab_report_data_to_lab_records,
)

LabReportData = lab_parser.LabReportData
PatientInfo = lab_parser.PatientInfo
ReportMetadata = lab_parser.ReportMetadata
ResultFlag = lab_parser.ResultFlag
TestPanel = lab_parser.TestPanel
TestResult = lab_parser.TestResult


def test_merge_lab_report_concat_same_panel():
    r1 = LabReportData(
        patient=PatientInfo(name="Ali", patient_id=None),
        metadata=ReportMetadata(lab_name="Lab A"),
        panels=[
            TestPanel(
                panel_name="CBC",
                tests=[
                    TestResult(
                        test_name="WBC",
                        value="7",
                        unit="10^3/uL",
                        reference_range="4-11",
                        flag=ResultFlag.normal,
                    )
                ],
            )
        ],
        notes="p1",
    )
    r2 = LabReportData(
        patient=PatientInfo(name=None, patient_id="123"),
        metadata=ReportMetadata(lab_name=None, report_date="2025-01-02"),
        panels=[
            TestPanel(
                panel_name="CBC",
                tests=[
                    TestResult(
                        test_name="HGB",
                        value="14",
                        unit="g/dL",
                        reference_range="12-16",
                        flag=ResultFlag.normal,
                    )
                ],
            ),
            TestPanel(
                panel_name="Lipids",
                tests=[
                    TestResult(
                        test_name="Chol",
                        value="166",
                        unit="mg/dL",
                        reference_range="50-200",
                        flag=ResultFlag.high,
                    )
                ],
            ),
        ],
        notes=None,
    )
    m = merge_lab_report_data_pages([r1, r2])
    assert m.patient.name == "Ali"
    assert m.patient.patient_id == "123"
    assert m.metadata.lab_name == "Lab A"
    assert m.metadata.report_date == "2025-01-02"
    cbc = next(p for p in m.panels if p.panel_name == "CBC")
    assert len(cbc.tests) == 2
    assert cbc.tests[0].test_name == "WBC"
    assert cbc.tests[1].test_name == "HGB"
    assert m.notes == "p1"


def test_reconcile_vlm_high_flag_inside_reference_range():
    st, crit = _status_and_critical_from_flag(
        ResultFlag.high, 166.0, 50.0, 200.0
    )
    assert st == LabStatus.normal
    assert crit is False


def test_reconcile_keeps_high_when_above_range():
    st, crit = _status_and_critical_from_flag(
        ResultFlag.high, 220.0, 50.0, 200.0
    )
    assert st == LabStatus.abnormal_high
    assert crit is False


def test_reconcile_normal_flag_when_value_above_range():
    st, crit = _status_and_critical_from_flag(
        ResultFlag.normal, 220.0, 50.0, 200.0
    )
    assert st == LabStatus.abnormal_high
    assert crit is False


def test_parse_reference_range_unicode_dash_and_order():
    assert _parse_reference_range_maybe("50\u2013200 mg/dl") == (50.0, 200.0)
    assert _parse_reference_range_maybe("200-50") == (50.0, 200.0)


def test_two_sided_range_ignores_vlm_high_when_value_in_band():
    r = LabReportData(
        patient=PatientInfo(),
        metadata=ReportMetadata(lab_name="L", report_date="2025-01-01"),
        panels=[
            TestPanel(
                panel_name="Lipids",
                tests=[
                    TestResult(
                        test_name="Cholesterol",
                        value="166",
                        unit="mg/dL",
                        reference_range="50-200",
                        flag=ResultFlag.high,
                    )
                ],
            )
        ],
        notes=None,
    )
    records = convert_lab_report_data_to_lab_records(r)
    assert records[0].results[0].status == LabStatus.normal


def test_open_ended_range_still_uses_flag_path():
    """'< 200' style refs use sentinels; flag/reconcile path must apply."""
    st, cr = _status_and_critical_from_flag(
        ResultFlag.high,
        220.0,
        -1e308,
        200.0,
    )
    assert st == LabStatus.abnormal_high
    assert cr is False


def test_convert_record_reconciles_inverted_bounds_with_high_flag():
    """VLM may flip 50-200 as 200-50; value in band must still be normal."""
    r = LabReportData(
        patient=PatientInfo(),
        metadata=ReportMetadata(lab_name="L", report_date="2025-01-01"),
        panels=[
            TestPanel(
                panel_name="Lipids",
                tests=[
                    TestResult(
                        test_name="Cholesterol",
                        value="166",
                        unit="mg/dL",
                        reference_range="200-50",
                        flag=ResultFlag.high,
                    )
                ],
            )
        ],
        notes=None,
    )
    records = convert_lab_report_data_to_lab_records(r)
    assert len(records) == 1
    assert records[0].results[0].status == LabStatus.normal
    assert records[0].results[0].reference_range_low == 50.0
    assert records[0].results[0].reference_range_high == 200.0

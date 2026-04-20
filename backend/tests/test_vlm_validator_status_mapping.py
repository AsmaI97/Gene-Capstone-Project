import unittest

from backend.app.domain.models import LabStatus
from backend.app.services.model1_extraction.parser import LabReportData
from backend.app.services.model1_extraction.validator import (
    convert_lab_report_data_to_lab_records,
)


def _build_report(
    *,
    value: str,
    reference_range: str,
    flag: str | None,
    test_name: str = "Glucose",
    unit: str = "mg/dL",
) -> LabReportData:
    payload = {
        "patient": {
            "name": None,
            "patient_id": None,
            "date_of_birth": None,
            "gender": None,
            "age": None,
        },
        "metadata": {
            "report_date": "2026-01-01",
            "lab_name": "Test Lab",
            "ordering_physician": None,
            "specimen_type": None,
            "collection_date": None,
            "accession_number": None,
        },
        "panels": [
            {
                "panel_name": "Chemistry",
                "tests": [
                    {
                        "test_name": test_name,
                        "value": value,
                        "unit": unit,
                        "reference_range": reference_range,
                        "flag": flag,
                    }
                ],
            }
        ],
        "notes": None,
    }
    return LabReportData.model_validate(payload)


class TestVlmValidatorStatusMapping(unittest.TestCase):
    def _single_result(self, report: LabReportData):
        records = convert_lab_report_data_to_lab_records(report)
        self.assertEqual(len(records), 1)
        self.assertEqual(len(records[0].results), 1)
        return records[0].results[0]

    def test_high_flag_but_value_in_range_stored_as_normal(self):
        report = _build_report(value="90", reference_range="70-100", flag="high")
        result = self._single_result(report)
        self.assertEqual(result.status, LabStatus.normal)
        self.assertFalse(result.is_critical)

    def test_normal_flag_but_value_above_range_stored_as_abnormal_high(self):
        report = _build_report(value="120", reference_range="70-100", flag="normal")
        result = self._single_result(report)
        self.assertEqual(result.status, LabStatus.abnormal_high)
        self.assertFalse(result.is_critical)

    def test_critical_flag_keeps_criticality_but_uses_numeric_direction(self):
        report = _build_report(value="120", reference_range="70-100", flag="critical_low")
        result = self._single_result(report)
        self.assertEqual(result.status, LabStatus.abnormal_high)
        self.assertTrue(result.is_critical)

    def test_inequality_ranges_are_still_interpreted_correctly(self):
        report = _build_report(value="80", reference_range="< 100", flag="high")
        result = self._single_result(report)
        self.assertEqual(result.status, LabStatus.normal)
        self.assertFalse(result.is_critical)

    def test_ldl_textual_reference_prefers_embedded_inequality(self):
        report = _build_report(
            test_name="LDL",
            value="95",
            reference_range="Optimal: <100; Borderline: 100-129; High: >=130",
            flag="high",
        )
        result = self._single_result(report)
        self.assertEqual(result.status, LabStatus.normal)
        self.assertFalse(result.is_critical)

    def test_unit_is_normalized_from_noisy_format(self):
        report = _build_report(
            value="95",
            reference_range="70-100",
            flag="normal",
            unit=" mg / dL * ",
        )
        result = self._single_result(report)
        self.assertEqual(result.unit, "mg/dL")


if __name__ == "__main__":
    unittest.main()

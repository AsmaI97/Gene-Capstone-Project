"""
File: doc_report_service.py
Purpose: Builds doctor report payloads and delegates PDF rendering.
Used by: `backend/app/features/model4_routes.py`.
"""

from datetime import datetime

from app.domain.schemas import DoctorReportPayload
from app.repositories.doc_report_repo import ReportRepository
from app.services.model4_doc_report.pdf_render import PDFRenderService


class DoctorReportService:
    def __init__(self):
        self.repo = ReportRepository()
        self.pdf_service = PDFRenderService()

    def build_payload(self, user_id: str) -> DoctorReportPayload:
        profile = self.repo.get_user_profile(user_id)
        if not profile:
            raise ValueError("User not found")

        conditions = self.repo.get_active_conditions(user_id)
        medications = self.repo.get_active_medications(user_id)
        recent_labs = self.repo.get_recent_lab_records(user_id)
        family_history = self.repo.get_family_history(user_id)
        insights = self.repo.get_active_insights(user_id)

        return DoctorReportPayload(
            patient={
                "name": profile["name"],
                "age": profile.get("age"),
                "gender": profile.get("gender"),
                "generated_at": datetime.now().strftime("%Y-%m-%d"),
            },
            conditions=[
                {
                    "name": c.get("name_ar") or c.get("name") or "—",
                    "status": c.get("status"),
                    "diagnosed_date": c.get("diagnosed_date"),
                }
                for c in conditions
            ],
            medications=[
                {
                    "name_ar": m.get("name_ar") or "—",
                    "name_en": m.get("name_en"),
                    "dosage": m.get("dose"),
                    "frequency": m.get("frequency"),
                    "start_date": m.get("start_date"),
                    "end_date": m.get("end_date"),
                    "is_active": not bool(m.get("end_date")),
                }
                for m in medications
            ],
            recent_labs=[
                {
                    "date": l.get("test_date"),
                    "test_type": l.get("test_type"),
                    "lab_name": l.get("lab_name"),
                    "abnormal_count": len(
                        [
                            r for r in (l.get("results") or [])
                            if str(r.get("status", "")).lower() in {"abnormal_high", "abnormal_low", "borderline"}
                        ]
                    ),
                    "results": [
                        {
                            "parameter_name": r.get("parameter_name"),
                            "value": r.get("value"),
                            "unit": r.get("unit"),
                            "status": r.get("status"),
                            "reference_range": (
                                f"{r.get('reference_range_low', '—')} - {r.get('reference_range_high', '—')}"
                                if (r.get("reference_range_low") is not None or r.get("reference_range_high") is not None)
                                else None
                            ),
                        }
                        for r in (l.get("results") or [])
                    ],
                }
                for l in recent_labs
            ],
            family_history=[
                {
                    "relationship": f.get("member"),
                    "condition_name": f.get("condition_ar") or f.get("condition_en") or "—",
                    "age_of_onset": f.get("onset_age"),
                    "status": f.get("status"),
                }
                for f in family_history
            ],
            insights=[
                {
                    "text_ar": i.get("summary_ar"),
                    "severity": i.get("severity"),
                }
                for i in insights
                if i.get("summary_ar")
            ],
            recommendations=[
                "يرجى مراجعة النتائج غير الطبيعية مع الطبيب.",
                "يرجى أخذ التاريخ العائلي والأدوية الحالية بعين الاعتبار أثناء التقييم.",
            ],
        )

    def generate_doctor_report(self, user_id: str) -> bytes:
        payload = self.build_payload(user_id)
        return self.pdf_service.render(payload)

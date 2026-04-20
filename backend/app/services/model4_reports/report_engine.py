from datetime import datetime

from app.repositories.report_repository import ReportRepository
from app.schemas.doctor_report import DoctorReportPayload
from app.services.pdf_render_service import PDFRenderService


class DoctorReportService:
    def __init__(self):
        self.repo = ReportRepository()
        self.pdf_service = PDFRenderService()

    async def build_payload(self, user_id: str) -> DoctorReportPayload:
        profile = await self.repo.get_user_profile(user_id)
        conditions = await self.repo.get_active_conditions(user_id)
        medications = await self.repo.get_active_medications(user_id)
        recent_labs = await self.repo.get_recent_lab_records(user_id)
        family_history = await self.repo.get_family_history(user_id)
        insights = await self.repo.get_active_insights(user_id)

        return DoctorReportPayload(
            patient={
                "name": profile["name"],
                "age": profile.get("age"),
                "gender": profile.get("gender"),
                "generated_at": datetime.now().strftime("%Y-%m-%d"),
            },
            conditions=conditions,
            medications=medications,
            recent_labs=recent_labs,
            family_history=family_history,
            insights=insights,
            recommendations=[
                "يرجى مراجعة النتائج غير الطبيعية مع الطبيب.",
                "يرجى أخذ التاريخ العائلي والأدوية الحالية بعين الاعتبار أثناء التقييم.",
            ],
        )

    async def generate_doctor_report(self, user_id: str) -> bytes:
        payload = await self.build_payload(user_id)
        return self.pdf_service.render(payload)
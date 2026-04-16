from fastapi import APIRouter
from fastapi.responses import Response

from app.services.doctor_report_service import DoctorReportService

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.post("/doctor")
async def generate_doctor_report():
    service = DoctorReportService()
    pdf_bytes = await service.generate_doctor_report(user_id="demo-user")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="doctor-report.pdf"'},
    )
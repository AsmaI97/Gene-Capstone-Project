"""
File: model4_routes.py
Purpose: Doctor report endpoints for preview JSON and generated PDF output.
Used by: frontend report actions and `/reports` router mounted by `main.py`.
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from app.api.auth_dependencies import get_current_user_id, require_same_user
from app.services.model4_doc_report.doc_report_service import DoctorReportService

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("/doctor/{user_id}/preview")
def preview_doctor_report(
    user_id: str,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    service = DoctorReportService()
    try:
        return service.build_payload(user_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/doctor/{user_id}/pdf")
def generate_doctor_report_pdf(
    user_id: str,
    current_user_id: str = Depends(get_current_user_id),
):
    require_same_user(user_id, current_user_id)
    service = DoctorReportService()
    try:
        pdf_bytes = service.generate_doctor_report(user_id=user_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="doctor-report-{user_id}.pdf"'},
    )

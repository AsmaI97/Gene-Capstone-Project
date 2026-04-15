from fastapi import APIRouter, UploadFile, status

from app.schemas.vlm import AnalyzeErrorResponse, AnalyzeResponse
from app.services.image import read_and_validate, save_bytes_to_disk
from app.services.vlm import analyze_lab_report

router = APIRouter(prefix="/vlm", tags=["VLM"])


@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    status_code=status.HTTP_200_OK,
    responses={
        413: {"model": AnalyzeErrorResponse, "description": "File too large"},
        422: {"model": AnalyzeErrorResponse, "description": "Invalid file"},
        502: {"model": AnalyzeErrorResponse, "description": "VLM service error"},
        503: {"model": AnalyzeErrorResponse, "description": "VLM not configured"},
    },
    summary="Upload a lab report image and extract structured data via VLM",
)
async def analyze(image: UploadFile):
    contents, content_type, original_filename = await read_and_validate(image)

    upload_info = save_bytes_to_disk(contents, content_type, original_filename)

    lab_report = await analyze_lab_report(contents, content_type)

    return AnalyzeResponse(
        upload_id=upload_info.upload_id,
        original_filename=original_filename,
        lab_report=lab_report,
    )

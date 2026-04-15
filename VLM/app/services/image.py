import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.config import (
    ALLOWED_EXTENSIONS,
    ALLOWED_IMAGE_TYPES,
    MAX_IMAGE_SIZE_BYTES,
    MAX_IMAGE_SIZE_MB,
    UPLOAD_DIR,
)
from app.schemas.vlm import ImageUploadResponse


def _validate_extension(filename: str) -> None:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"File extension '{ext}' is not allowed. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )


def _validate_content_type(content_type: str | None) -> None:
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Content type '{content_type}' is not allowed. Allowed: {', '.join(sorted(ALLOWED_IMAGE_TYPES))}",
        )


async def read_and_validate(file: UploadFile) -> tuple[bytes, str, str]:
    """Validate the upload and return (bytes, content_type, original_filename)."""
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Filename is required.",
        )

    _validate_extension(file.filename)
    _validate_content_type(file.content_type)

    contents = await file.read()

    if len(contents) == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Uploaded file is empty.",
        )

    if len(contents) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {MAX_IMAGE_SIZE_MB}MB.",
        )

    return contents, file.content_type, file.filename


def save_bytes_to_disk(
    contents: bytes, content_type: str, original_filename: str
) -> ImageUploadResponse:
    """Persist already-validated image bytes to disk and return metadata."""
    upload_id = uuid.uuid4().hex
    ext = Path(original_filename).suffix.lower()
    stored_filename = f"{upload_id}{ext}"
    dest = UPLOAD_DIR / stored_filename

    dest.write_bytes(contents)

    return ImageUploadResponse(
        filename=stored_filename,
        original_filename=original_filename,
        content_type=content_type,
        size_bytes=len(contents),
        upload_id=upload_id,
    )


async def save_upload(file: UploadFile) -> ImageUploadResponse:
    """Validate and save an uploaded file. Convenience wrapper."""
    contents, content_type, original_filename = await read_and_validate(file)
    return save_bytes_to_disk(contents, content_type, original_filename)

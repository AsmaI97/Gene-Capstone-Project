"""
File: vlm_engine.py
Purpose: VLM-powered lab report extraction, sanitization, and persistence flow.
Used by: records extraction endpoint in `features/records_routes.py`.

PDF uploads: each page is rendered with **selective text-based PII redaction**
(`pdf_redaction.py`, PyMuPDF spans) — not fixed full-width header masks.
Raster images still use `_mask_private_image_regions` until OCR-based redaction exists.
See `docs/pdf-selective-redaction.md`.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from io import BytesIO
from pathlib import Path
from typing import Callable, Optional

import openai
import yaml
from jinja2 import BaseLoader, Environment
from openai import AsyncOpenAI

from app.repositories.data_repo import insert_lab_records
from app.services.model1_extraction.exceptions import (
    ExtractionConfigError,
    ExtractionProviderError,
    ExtractionRequestError,
    ExtractionResponseParseError,
)
from app.services.model1_extraction.parser import (
    LabReportData,
    merge_lab_report_data_pages,
    parse_vlm_json,
)
from app.services.model1_extraction.pdf_redaction import (
    get_redaction_debug_dir,
    log_redaction_page_summary,
    render_pdf_bytes_to_redacted_png_pages,
)
from app.services.model1_extraction.validator import (
    convert_lab_report_data_to_lab_records,
)

logger = logging.getLogger(__name__)


_client: AsyncOpenAI | None = None


def _get_env_str(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def _get_env_int(key: str, default: int) -> int:
    raw = os.environ.get(key, str(default))
    try:
        return int(raw)
    except ValueError:
        return default


def _get_env_float(key: str, default: float) -> float:
    raw = os.environ.get(key, str(default))
    try:
        return float(raw)
    except ValueError:
        return default


def _emit_progress(
    progress_callback: Optional[Callable[[str, str], None]],
    step_id: str,
    label: str,
) -> None:
    if progress_callback:
        progress_callback(step_id, label)
    logger.info("[model1-checklist] %s - %s", step_id, label)


def _is_pdf_payload(data: bytes, content_type: str | None) -> bool:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct == "application/pdf":
        return True
    return len(data) >= 4 and data[:4] == b"%PDF"


def _sniff_image_content_type(data: bytes) -> str | None:
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 2 and data[:2] in (b"II", b"MM"):
        return "image/tiff"
    if len(data) >= 2 and data[:2] == b"BM":
        return "image/bmp"
    return None


def prepare_vlm_image_pages(
    data: bytes,
    content_type: str | None,
) -> list[tuple[bytes, str]]:
    """
    Normalize uploads into one or more raster images for the VLM.

    - PDF: one PNG per page
    - Raster image: a single (bytes, content_type) pair
    """
    max_mb = _get_env_int("MAX_IMAGE_SIZE_MB", 10)
    max_bytes = max_mb * 1024 * 1024
    if not data:
        raise ExtractionRequestError("Upload is empty.")
    if len(data) > max_bytes:
        raise ExtractionRequestError(f"Upload too large. Max allowed is {max_mb}MB.")

    ct = (content_type or "").split(";")[0].strip().lower()

    if _is_pdf_payload(data, ct):
        max_pages_cfg = _get_env_int("VLM_PDF_MAX_PAGES", 0)
        zoom = max(1.0, _get_env_float("VLM_PDF_RENDER_ZOOM", 2.0))
        try:
            pages, plans = render_pdf_bytes_to_redacted_png_pages(
                data,
                zoom=zoom,
                max_pages=max_pages_cfg,
                debug_dir=get_redaction_debug_dir(),
            )
        except ExtractionRequestError:
            raise
        except Exception as exc:
            raise ExtractionConfigError(
                f"PDF selective redaction failed: {exc}. Ensure PyMuPDF is installed."
            ) from exc
        if not pages:
            raise ExtractionRequestError("PDF has no pages.")
        for plan in plans:
            log_redaction_page_summary(plan)
        for png in pages:
            if len(png) > max_bytes:
                raise ExtractionRequestError(
                    f"A single rendered PDF page exceeds max size ({max_mb}MB). "
                    "Raise MAX_IMAGE_SIZE_MB, lower VLM_PDF_RENDER_ZOOM, or set VLM_PDF_MAX_PAGES."
                )
        return [(png, "image/png") for png in pages]

    if not ct or ct == "application/octet-stream":
        sniffed = _sniff_image_content_type(data)
        if sniffed:
            ct = sniffed

    if not ct or ct == "application/octet-stream":
        raise ExtractionRequestError(
            "Could not determine image type. Provide a supported image Content-Type "
            "or upload a PDF."
        )

    return [(data, ct)]


def _mask_private_image_regions(
    image_bytes: bytes,
    content_type: str,
) -> tuple[bytes, str]:
    """
    Privacy masking before sending image to the VLM provider.

    Full-width header masking was removing **report/collection dates**, which are often
    printed in the **center** band under the lab letterhead. We mask **left and right
    header strips** (typical patient name / ID / DOB columns) plus the **footer**, and
    leave the middle of the header unmasked so dates stay visible.

    Env (optional tuning):
      VLM_PII_MASK_TOP_RATIO — header band height (default 0.20)
      VLM_PII_MASK_HEADER_SIDE_RATIO — each side strip as fraction of width (default 0.38)
      VLM_PII_MASK_HEADER_CENTER_MIN_RATIO — minimum center column kept clear (default 0.22)
      VLM_PII_MASK_BOTTOM_RATIO — footer height (default 0.08)
    """
    try:
        from PIL import Image, ImageDraw  # type: ignore
    except Exception as exc:
        raise ExtractionConfigError(
            "Pillow is required for privacy masking. Install with: pip install pillow"
        ) from exc

    with Image.open(BytesIO(image_bytes)) as img:
        working = img.convert("RGB")
        width, height = working.size
        draw = ImageDraw.Draw(working)

        top_ratio = _get_env_float("VLM_PII_MASK_TOP_RATIO", 0.20)
        footer_ratio = _get_env_float("VLM_PII_MASK_BOTTOM_RATIO", 0.08)
        side_ratio = _get_env_float("VLM_PII_MASK_HEADER_SIDE_RATIO", 0.38)
        center_min = _get_env_float("VLM_PII_MASK_HEADER_CENTER_MIN_RATIO", 0.22)

        top_h = max(1, int(height * top_ratio))
        footer_h = max(1, int(height * footer_ratio))
        max_side_w = max(0, (width * (1.0 - center_min)) / 2.0)
        side_w = int(min(width * side_ratio, max_side_w))

        # Left / right header strips only (preserve center for report date, accession, etc.)
        if side_w > 0 and top_h > 0:
            draw.rectangle([(0, 0), (side_w, top_h)], fill="black")
            draw.rectangle([(width - side_w, 0), (width, top_h)], fill="black")
        # Footer / signature band
        draw.rectangle([(0, height - footer_h), (width, height)], fill="black")

        out = BytesIO()
        working.save(out, format="PNG")
        return out.getvalue(), "image/png"


def _sanitize_extracted_patient_data(report: LabReportData) -> LabReportData:
    """
    Extra defense: remove direct personal identifiers from extracted JSON payload.
    """
    report.patient.name = None
    report.patient.patient_id = None
    report.patient.date_of_birth = None
    report.metadata.ordering_physician = None
    report.metadata.accession_number = None
    return report


def get_client() -> AsyncOpenAI:
    global _client
    if _client is not None:
        return _client

    # VLM now prefers a dedicated Groq key, while keeping OPENAI_API_KEY
    # as backward-compatible fallback for existing deployments.
    api_key = _get_env_str("GROQ_API_KEY", "") or _get_env_str("OPENAI_API_KEY", "")
    if not api_key:
        raise ExtractionConfigError(
            "VLM API key is not configured. Set GROQ_API_KEY (preferred) "
            "or OPENAI_API_KEY (legacy fallback)."
        )

    base_url = _get_env_str(
        "OPENAI_BASE_URL", "https://api.groq.com/openai/v1"
    )
    _client = AsyncOpenAI(api_key=api_key, base_url=base_url)
    return _client


class PromptTemplate:
    def __init__(self, system: str, user: str):
        self._env = Environment(loader=BaseLoader(), keep_trailing_newline=True)
        self._system = system
        self._user = user

    def render_system(self, *, extra_instructions: str) -> str:
        return self._env.from_string(self._system).render(
            extra_instructions=extra_instructions
        ).strip()

    def render_user(self, *, context: str) -> str:
        return self._env.from_string(self._user).render(context=context).strip()


def load_prompt(template_name: str = "lab_report") -> PromptTemplate:
    prompts_dir = Path(__file__).parent / "prompts"
    path = prompts_dir / f"{template_name}.yaml"
    if not path.exists():
        raise ExtractionConfigError(f"Prompt template not found: {path}")

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return PromptTemplate(system=data["system"], user=data["user"])


def validate_image_bytes(image_bytes: bytes, content_type: str | None) -> None:
    if not image_bytes:
        raise ExtractionRequestError("Image bytes are empty.")

    if not content_type:
        raise ExtractionRequestError("Missing content_type for image.")

    allowed_types = {
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/tiff",
        "image/bmp",
    }
    if content_type not in allowed_types:
        raise ExtractionRequestError(f"Unsupported content_type: {content_type}")

    max_mb = _get_env_int("MAX_IMAGE_SIZE_MB", 10)
    max_bytes = max_mb * 1024 * 1024
    if len(image_bytes) > max_bytes:
        raise ExtractionRequestError(
            f"Image too large. Max allowed is {max_mb}MB."
        )


async def _extract_lab_report_vlm_single_image(
    *,
    safe_image_bytes: bytes,
    safe_content_type: str,
    extra_instructions: str | None,
    context: str | None,
    progress_callback: Optional[Callable[[str, str], None]],
    page_index: int,
    page_total: int,
) -> LabReportData:
    """Run one VLM request on an already-masked raster page."""
    client = get_client()
    prompt = load_prompt("lab_report")

    _emit_progress(progress_callback, "prepare_prompt", "Prepared extraction prompt")
    b64 = base64.b64encode(safe_image_bytes).decode("ascii")
    data_uri = f"data:{safe_content_type};base64,{b64}"

    system_msg = prompt.render_system(extra_instructions=extra_instructions or "")
    user_msg = prompt.render_user(context=context or "")

    model = _get_env_str("VLM_MODEL", "meta-llama/llama-4-scout-17b-16e-instruct")
    max_tokens = _get_env_int("VLM_MAX_TOKENS", 8192)
    temperature = _get_env_float("VLM_TEMPERATURE", 0.1)

    if page_total > 1:
        infer_label = f"VLM extraction page {page_index + 1} of {page_total}"
    else:
        infer_label = "Sent masked report to VLM"

    try:
        _emit_progress(progress_callback, "vlm_inference", infer_label)
        response = await client.chat.completions.create(
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_msg},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_msg},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                },
            ],
        )
    except openai.BadRequestError as e:
        raise ExtractionRequestError(
            f"VLM rejected the request: {getattr(e, 'message', str(e))}"
        ) from e
    except openai.APIError as e:
        raise ExtractionProviderError(
            f"VLM service error: {getattr(e, 'message', str(e))}"
        ) from e

    raw = response.choices[0].message.content
    logger.info("VLM raw response (page %s/%s): %s", page_index + 1, page_total, raw)
    _emit_progress(progress_callback, "parse_response", "Parsed VLM JSON response")
    return parse_vlm_json(raw)


async def extract_lab_report_from_image(
    image_bytes: bytes,
    content_type: str,
    extra_instructions: str | None = None,
    context: str | None = None,
    progress_callback: Optional[Callable[[str, str], None]] = None,
) -> LabReportData:
    """
    Extract the raw VLM JSON structure from a lab report image.
    Accepts common image types or PDF (rasterized server-side, one VLM call per page).
    """
    raw_upload = image_bytes
    raw_ct = content_type
    pages = prepare_vlm_image_pages(image_bytes, content_type)

    is_pdf = _is_pdf_payload(raw_upload, (raw_ct or "").split(";")[0].strip().lower())
    if is_pdf:
        _emit_progress(
            progress_callback,
            "pdf_rasterize",
            f"Rasterized PDF to {len(pages)} page(s) with selective text-based PII redaction",
        )

    _emit_progress(progress_callback, "validate_input", "Validated image payload")

    reports: list[LabReportData] = []
    for idx, (page_bytes, page_ct) in enumerate(pages):
        validate_image_bytes(image_bytes=page_bytes, content_type=page_ct)

        if is_pdf:
            safe_image_bytes, safe_content_type = page_bytes, page_ct
            _emit_progress(
                progress_callback,
                "mask_pii",
                "PDF PII redaction applied per page (no fixed image mask)"
                + (f" — page {idx + 1}/{len(pages)}" if len(pages) > 1 else ""),
            )
        else:
            _emit_progress(
                progress_callback,
                "mask_pii",
                "Masked private data before VLM call (raster image strip mask)"
                + (f" (page {idx + 1}/{len(pages)})" if len(pages) > 1 else ""),
            )
            safe_image_bytes, safe_content_type = _mask_private_image_regions(
                image_bytes=page_bytes,
                content_type=page_ct,
            )

        page_ctx_parts: list[str] = []
        if context:
            page_ctx_parts.append(context)
        if len(pages) > 1:
            page_ctx_parts.append(
                f"This image is page {idx + 1} of {len(pages)} of the same laboratory report. "
                "Extract every test result visible on this page only."
            )
        page_context = "\n".join(page_ctx_parts) if page_ctx_parts else ""

        parsed = await _extract_lab_report_vlm_single_image(
            safe_image_bytes=safe_image_bytes,
            safe_content_type=safe_content_type,
            extra_instructions=extra_instructions,
            context=page_context or None,
            progress_callback=progress_callback,
            page_index=idx,
            page_total=len(pages),
        )
        reports.append(parsed)

    merged = merge_lab_report_data_pages(reports)
    _emit_progress(
        progress_callback,
        "sanitize_output",
        "Removed personal identifiers from parsed payload",
    )
    return _sanitize_extracted_patient_data(merged)


async def extract_convert_store_lab_report(
    user_id: str,
    image_bytes: bytes,
    content_type: str,
    *,
    extra_instructions: str | None = None,
    context: str | None = None,
    progress_callback: Optional[Callable[[str, str], None]] = None,
) -> list["LabRecord"]:
    """
    End-to-end helper:
      1) extract raw VLM JSON
      2) convert into backend LabRecord/LabResult
      3) store into Supabase (lab_records table)

    Note: this is intentionally FastAPI-agnostic so you can wire it later.
    """
    lab_report = await extract_lab_report_from_image(
        image_bytes=image_bytes,
        content_type=content_type,
        extra_instructions=extra_instructions,
        context=context,
        progress_callback=progress_callback,
    )
    _emit_progress(progress_callback, "convert_records", "Converted VLM output into lab records")
    records = convert_lab_report_data_to_lab_records(lab_report)

    # Convert Pydantic models to DB-ready dicts handled inside repository.
    _emit_progress(progress_callback, "store_records", "Stored extracted records in database")
    insert_lab_records(user_id=user_id, records=records)
    _emit_progress(progress_callback, "done", "Extraction pipeline completed")
    return records


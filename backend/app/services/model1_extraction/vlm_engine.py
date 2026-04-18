"""
File: vlm_engine.py
Purpose: VLM-powered lab report extraction, sanitization, and persistence flow.
Used by: records extraction endpoint in `features/records_routes.py`.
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

from backend.app.repositories.data_repo import insert_lab_records
from backend.app.services.model1_extraction.exceptions import (
    ExtractionConfigError,
    ExtractionProviderError,
    ExtractionRequestError,
    ExtractionResponseParseError,
)
from backend.app.services.model1_extraction.parser import LabReportData, parse_vlm_json
from backend.app.services.model1_extraction.validator import (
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


def _mask_private_image_regions(
    image_bytes: bytes,
    content_type: str,
) -> tuple[bytes, str]:
    """
    Strict privacy masking before sending image to the VLM provider.
    Masks likely-PII regions (header/footer) in the report.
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

        top_ratio = _get_env_float("VLM_PII_MASK_TOP_RATIO", 0.18)
        footer_ratio = _get_env_float("VLM_PII_MASK_BOTTOM_RATIO", 0.08)
        corner_ratio = _get_env_float("VLM_PII_MASK_CORNER_RATIO", 0.32)

        top_h = int(height * top_ratio)
        footer_h = int(height * footer_ratio)
        right_w = int(width * corner_ratio)

        # Header area (patient name, MRN, DOB are commonly here)
        draw.rectangle([(0, 0), (width, top_h)], fill="black")
        # Top-right metadata block (IDs/accession numbers are often here)
        draw.rectangle([(width - right_w, 0), (width, int(height * 0.35))], fill="black")
        # Footer/signature area (often has identifying details)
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

    api_key = _get_env_str("OPENAI_API_KEY", "")
    if not api_key:
        raise ExtractionConfigError("OPENAI_API_KEY is not configured.")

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


async def extract_lab_report_from_image(
    image_bytes: bytes,
    content_type: str,
    extra_instructions: str | None = None,
    context: str | None = None,
    progress_callback: Optional[Callable[[str, str], None]] = None,
) -> LabReportData:
    """
    Extract the raw VLM JSON structure from a lab report image.
    """
    _emit_progress(progress_callback, "validate_input", "Validated image payload")
    validate_image_bytes(image_bytes=image_bytes, content_type=content_type)

    _emit_progress(progress_callback, "mask_pii", "Masked private data before VLM call")
    safe_image_bytes, safe_content_type = _mask_private_image_regions(
        image_bytes=image_bytes,
        content_type=content_type,
    )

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

    try:
        _emit_progress(progress_callback, "vlm_inference", "Sent masked report to VLM")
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
    logger.info("VLM raw response: %s", raw)
    _emit_progress(progress_callback, "parse_response", "Parsed VLM JSON response")
    parsed = parse_vlm_json(raw)
    _emit_progress(progress_callback, "sanitize_output", "Removed personal identifiers from parsed payload")
    return _sanitize_extracted_patient_data(parsed)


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


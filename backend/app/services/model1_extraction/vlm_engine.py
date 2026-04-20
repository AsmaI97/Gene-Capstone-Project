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

from app.repositories.data_repo import insert_lab_records
from app.services.model1_extraction.exceptions import (
    ExtractionConfigError,
    ExtractionProviderError,
    ExtractionRequestError,
    ExtractionResponseParseError,
)
from app.services.model1_extraction.parser import LabReportData, parse_vlm_json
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


def _parse_model_candidates(primary_model: str) -> list[str]:
    """
    Build ordered model candidates from the primary model + optional fallbacks.
    Env format:
      VLM_MODEL_FALLBACKS=model-a,model-b,model-c
    """
    seen: set[str] = set()
    out: list[str] = []

    def _add(m: str) -> None:
        mm = m.strip()
        if not mm or mm in seen:
            return
        seen.add(mm)
        out.append(mm)

    _add(primary_model)
    raw = _get_env_str("VLM_MODEL_FALLBACKS", "")
    if raw:
        for m in raw.split(","):
            _add(m)
    return out


def _get_vlm_api_key() -> str:
    # New preferred variable name for Friendli-backed VLM.
    friendli_token = _get_env_str("FRIENDLI_TOKEN", "").strip()
    if friendli_token:
        return friendli_token
    # Backward compatibility.
    return _get_env_str("OPENAI_API_KEY", "").strip()


def _get_vlm_base_url() -> str:
    # Prefer explicit Friendli URL if set.
    friendli_url = _get_env_str("FRIENDLI_URL", "").strip()
    if friendli_url:
        # We use the OpenAI-compatible SDK base URL root. For Friendli, ensure
        # we end at ".../v1" even if the env is set to "/dedicated" or a
        # chat-completions endpoint.
        base = friendli_url.strip().strip("\"'")
        base = base.removesuffix("/chat/completions").rstrip("/")
        if base.endswith("/dedicated"):
            base = f"{base}/v1"
        return base
    # Backward compatibility.
    return _get_env_str("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")


def _get_vlm_model() -> str:
    # New preferred model env var.
    friendli_model = _get_env_str("FRIENDLI_MODEL_ID", "").strip()
    if friendli_model:
        return friendli_model
    # Backward compatibility.
    return _get_env_str("VLM_MODEL", "meta-llama/llama-4-scout-17b-16e-instruct")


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


def _pdf_bytes_to_png_bytes(pdf_bytes: bytes) -> bytes:
    """
    Rasterize PDF for the vision model: up to N pages stacked vertically.
    """
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise ExtractionConfigError(
            "PDF uploads require PyMuPDF. Install with: pip install pymupdf"
        ) from exc

    from PIL import Image

    max_pages = max(1, _get_env_int("VLM_PDF_MAX_PAGES", 6))
    zoom = max(1.0, _get_env_float("VLM_PDF_RENDER_ZOOM", 2.0))

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        page_count = doc.page_count
        if page_count < 1:
            raise ExtractionRequestError("PDF has no pages.")
        n = min(page_count, max_pages)
        mat = fitz.Matrix(zoom, zoom)
        pil_pages: list[Image.Image] = []
        for i in range(n):
            page = doc.load_page(i)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            pil_pages.append(Image.open(BytesIO(pix.tobytes("png"))).convert("RGB"))

        if len(pil_pages) == 1:
            out = BytesIO()
            pil_pages[0].save(out, format="PNG", optimize=True)
            return out.getvalue()

        max_w = max(im.width for im in pil_pages)
        total_h = sum(im.height for im in pil_pages)
        combined = Image.new("RGB", (max_w, total_h), (255, 255, 255))
        y = 0
        for im in pil_pages:
            combined.paste(im, (0, y))
            y += im.height
        out = BytesIO()
        combined.save(out, format="PNG", optimize=True)
        return out.getvalue()
    finally:
        doc.close()


def normalize_lab_upload_to_image_bytes(
    data: bytes,
    content_type: str | None,
) -> tuple[bytes, str, bool]:
    """
    PDFs and bare octet-stream uploads are converted or sniffed so downstream
    steps always see a supported raster image type.
    """
    max_mb = _get_env_int("MAX_IMAGE_SIZE_MB", 10)
    max_bytes = max_mb * 1024 * 1024
    if not data:
        raise ExtractionRequestError("Upload is empty.")
    if len(data) > max_bytes:
        raise ExtractionRequestError(f"Upload too large. Max allowed is {max_mb}MB.")

    ct = (content_type or "").split(";")[0].strip().lower()

    if _is_pdf_payload(data, ct):
        png = _pdf_bytes_to_png_bytes(data)
        if len(png) > max_bytes:
            raise ExtractionRequestError(
                f"Rendered PDF image exceeds max size ({max_mb}MB). "
                "Try fewer pages (VLM_PDF_MAX_PAGES) or a smaller file."
            )
        return png, "image/png", True

    if not ct or ct == "application/octet-stream":
        sniffed = _sniff_image_content_type(data)
        if sniffed:
            ct = sniffed

    return data, ct, False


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

    enabled = _get_env_str("VLM_ENABLE_PII_MASK", "true").strip().lower()
    if enabled in {"0", "false", "no", "off"}:
        return image_bytes, content_type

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


async def _call_vlm_json(
    *,
    client: AsyncOpenAI,
    model: str,
    temperature: float,
    max_tokens: int,
    system_msg: str,
    user_content: list[dict],
) -> str:
    try:
        response = await client.chat.completions.create(
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_content},
            ],
        )
    except openai.NotFoundError:
        # Let caller handle provider "model not found" fallbacks.
        raise
    except openai.BadRequestError as e:
        raise ExtractionRequestError(
            f"VLM rejected the request: {getattr(e, 'message', str(e))}"
        ) from e
    except openai.APIError as e:
        raise ExtractionProviderError(
            f"VLM service error: {getattr(e, 'message', str(e))}"
        ) from e

    choice = response.choices[0]
    finish_reason = getattr(choice, "finish_reason", None)
    if finish_reason == "length":
        raise ExtractionProviderError(
            "VLM response was truncated due to token limit. "
            "Increase VLM_MAX_TOKENS or reduce report length/pages."
        )

    raw = choice.message.content
    if raw is None:
        raise ExtractionResponseParseError("VLM returned an empty response body.")
    return raw


async def _call_vlm_json_with_model_fallbacks(
    *,
    client: AsyncOpenAI,
    model_candidates: list[str],
    temperature: float,
    max_tokens: int,
    system_msg: str,
    user_content: list[dict],
) -> str:
    last_not_found: Exception | None = None
    for model in model_candidates:
        try:
            logger.info("Trying VLM model: %s", model)
            return await _call_vlm_json(
                client=client,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                system_msg=system_msg,
                user_content=user_content,
            )
        except openai.NotFoundError as e:
            last_not_found = e
            logger.warning("VLM model not found: %s", model)
            continue
        except ExtractionRequestError as e:
            msg = str(e).lower()
            # Some providers return "bad request" for unknown model IDs.
            if "model" in msg and ("not found" in msg or "does not exist" in msg):
                last_not_found = e
                logger.warning("VLM model unavailable: %s", model)
                continue
            raise

    if last_not_found is not None:
        raise ExtractionProviderError(
            "No available VLM model found. "
            "Check VLM_MODEL/VLM_MODEL_FALLBACKS for provider-supported model IDs."
        ) from last_not_found
    raise ExtractionProviderError("No VLM model candidates were configured.")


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

    api_key = _get_vlm_api_key()
    if not api_key:
        raise ExtractionConfigError(
            "VLM API token is not configured. Set FRIENDLI_TOKEN (or OPENAI_API_KEY)."
        )

    base_url = _get_vlm_base_url()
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
    Accepts common image types or PDF (rasterized server-side).
    """
    image_bytes, content_type, from_pdf = normalize_lab_upload_to_image_bytes(
        image_bytes, content_type
    )
    if from_pdf:
        _emit_progress(
            progress_callback,
            "pdf_rasterize",
            "Rasterized PDF to PNG for analysis",
        )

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

    model = _get_vlm_model()
    model_candidates = _parse_model_candidates(model)
    max_tokens = _get_env_int("VLM_MAX_TOKENS", 8192)
    temperature = _get_env_float("VLM_TEMPERATURE", 0.1)

    _emit_progress(progress_callback, "vlm_inference", "Sent masked report to VLM")
    first_pass_raw = await _call_vlm_json_with_model_fallbacks(
        client=client,
        model_candidates=model_candidates,
        temperature=temperature,
        max_tokens=max_tokens,
        system_msg=system_msg,
        user_content=[
            {"type": "text", "text": user_msg},
            {"type": "image_url", "image_url": {"url": data_uri}},
        ],
    )
    logger.info("VLM first-pass raw response: %s", first_pass_raw)
    _emit_progress(progress_callback, "parse_response", "Parsed first-pass VLM JSON")
    first_pass = parse_vlm_json(first_pass_raw)

    review_enabled = _get_env_str("VLM_ENABLE_REVIEW_PASS", "true").strip().lower()
    if review_enabled not in {"0", "false", "no", "off"}:
        _emit_progress(
            progress_callback,
            "vlm_review",
            "Ran a second VLM pass to fix omissions/inaccuracies",
        )
        review_user_msg = (
            "Review the extracted JSON against the same lab report image and correct it.\n"
            "Return ONLY corrected JSON in the exact same schema.\n"
            "Rules:\n"
            "- Do not drop any visible test rows.\n"
            "- Fix any incorrect values/units/reference ranges/flags.\n"
            "- Keep null when text is not clearly visible.\n"
            "- Never invent data.\n\n"
            f"Current extracted JSON:\n{first_pass.model_dump_json()}"
        )
        reviewed_raw = await _call_vlm_json_with_model_fallbacks(
            client=client,
            model_candidates=model_candidates,
            temperature=0.0,
            max_tokens=max_tokens,
            system_msg=system_msg,
            user_content=[
                {"type": "text", "text": review_user_msg},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ],
        )
        logger.info("VLM review-pass raw response: %s", reviewed_raw)
        parsed = parse_vlm_json(reviewed_raw)
    else:
        parsed = first_pass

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


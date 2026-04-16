from __future__ import annotations

import base64
import json
import logging
import os
from pathlib import Path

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
) -> LabReportData:
    """
    Extract the raw VLM JSON structure from a lab report image.
    """
    validate_image_bytes(image_bytes=image_bytes, content_type=content_type)

    client = get_client()
    prompt = load_prompt("lab_report")

    b64 = base64.b64encode(image_bytes).decode("ascii")
    data_uri = f"data:{content_type};base64,{b64}"

    system_msg = prompt.render_system(extra_instructions=extra_instructions or "")
    user_msg = prompt.render_user(context=context or "")

    model = _get_env_str("VLM_MODEL", "meta-llama/llama-4-scout-17b-16e-instruct")
    max_tokens = _get_env_int("VLM_MAX_TOKENS", 8192)
    temperature = _get_env_float("VLM_TEMPERATURE", 0.1)

    try:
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

    return parse_vlm_json(raw)


async def extract_convert_store_lab_report(
    user_id: str,
    image_bytes: bytes,
    content_type: str,
    *,
    extra_instructions: str | None = None,
    context: str | None = None,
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
    )
    records = convert_lab_report_data_to_lab_records(lab_report)

    # Convert Pydantic models to DB-ready dicts handled inside repository.
    insert_lab_records(user_id=user_id, records=records)
    return records


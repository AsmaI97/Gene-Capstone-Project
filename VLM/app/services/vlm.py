import base64
import json
import logging

import openai
from fastapi import HTTPException, status
from openai import AsyncOpenAI

logger = logging.getLogger(__name__)

from app.config import (
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    PROMPTS_DIR,
    VLM_MAX_TOKENS,
    VLM_MODEL,
    VLM_TEMPERATURE,
)
from app.prompts import load_prompt
from app.schemas.vlm import LabReportData

_client: AsyncOpenAI | None = None


def get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        if not OPENAI_API_KEY:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="OPENAI_API_KEY is not configured.",
            )
        _client = AsyncOpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
    return _client


async def analyze_lab_report(
    image_bytes: bytes,
    content_type: str,
    extra_instructions: str | None = None,
    context: str | None = None,
) -> LabReportData:
    client = get_client()
    prompt = load_prompt("lab_report", PROMPTS_DIR)

    b64 = base64.b64encode(image_bytes).decode()
    data_uri = f"data:{content_type};base64,{b64}"

    system_msg = prompt.render_system(
        extra_instructions=extra_instructions or "",
    )
    user_msg = prompt.render_user(
        context=context or "",
    )

    try:
        response = await client.chat.completions.create(
            model=VLM_MODEL,
            temperature=VLM_TEMPERATURE,
            max_tokens=VLM_MAX_TOKENS,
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
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"VLM rejected the request: {e.message}",
        )
    except openai.APIError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"VLM service error: {e.message}",
        )

    raw = response.choices[0].message.content
    logger.info("VLM raw response: %s", raw)

    try:
        data = json.loads(raw)
        return LabReportData.model_validate(data)
    except (json.JSONDecodeError, ValueError) as e:
        logger.error("VLM validation failed: %s\nRaw data: %s", e, raw)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"VLM returned invalid data: {e}",
        )

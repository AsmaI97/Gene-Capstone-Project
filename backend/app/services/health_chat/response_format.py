"""Lightweight post-checks so answers match the chosen route."""

from __future__ import annotations

import re

from app.domain.schemas import LLMResponse

_RECORD_REVIEW_PHRASES = (
    "بناءً على سجلاتك",
    "بناءً على بياناتك",
    "من تحليلاتك",
    "من نتائجك المخزنة",
    "based on your records",
    "based on your labs",
    "your stored results",
)

_URGENT_MARKERS = (
    "emergency",
    "urgent",
    "997",
    "911",
    "er",
    "hospital",
    "طوارئ",
    "الإسعاف",
    "مستشفى",
)


def ensure_general_health_voice(response: LLMResponse) -> LLMResponse:
    """Strip wording that implies personal records were reviewed (general path)."""
    text = response.response_text or ""
    lower = text.lower()
    for phrase in _RECORD_REVIEW_PHRASES:
        if phrase.lower() in lower:
            text = re.sub(re.escape(phrase), "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s{2,}", " ", text).strip()
    if not text:
        text = (
            "This is general health information only, not a diagnosis. "
            "For personal advice, talk to a qualified clinician."
        )
    response.response_text = text
    return response


def ensure_emergency_language(text: str) -> str:
    t = (text or "").strip()
    lower = t.lower()
    if any(m in lower for m in _URGENT_MARKERS):
        return t
    return (
        t
        + " Seek urgent in-person medical care or call your local emergency number immediately."
    ).strip()

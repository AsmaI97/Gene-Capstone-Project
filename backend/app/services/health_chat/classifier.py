"""Hybrid classifier: emergency → rules → optional OpenAI JSON."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from enum import Enum
from typing import Literal

from openai import OpenAI

from app.services.health_chat.domain_rules import (
    has_health_domain_term,
    rules_general_health_hint,
    rules_non_health,
    rules_patient_specific,
)
from app.services.health_chat.emergency_detector import is_emergency_or_high_risk

logger = logging.getLogger(__name__)

ChatRouterSource = Literal["rules", "llm", "fallback"]


class ChatRoute(str, Enum):
    emergency_or_high_risk = "emergency_or_high_risk"
    non_health = "non_health"
    general_health = "general_health"
    patient_specific_health = "patient_specific_health"


@dataclass
class ClassificationResult:
    route: ChatRoute
    source: ChatRouterSource


_ROUTER_SYSTEM = """You classify a single user message for a health assistant.
Return ONLY a JSON object with keys: "route", "confidence" (0 to 1).

Allowed route values exactly:
- "emergency_or_high_risk" — urgent symptoms, self-harm, stroke, severe allergic reaction, crushing chest pain, severe breathlessness.
- "non_health" — clearly not about health/wellness/medicine (coding, sports results, poems, jobs).
- "general_health" — education/general wellness, not asking about THIS user's records.
- "patient_specific_health" — needs the user's own labs, meds, trends, uploads, "my results", etc.

If unsure but message mentions body/symptoms/medicine, prefer "general_health" over "non_health".
If unsure between general vs patient-specific, prefer "patient_specific_health" only when the user clearly refers to their own data.

Examples:
- "What is vitamin D?" -> {"route":"general_health","confidence":0.95}
- "Summarize my labs" -> {"route":"patient_specific_health","confidence":0.95}
- "Explain Docker" -> {"route":"non_health","confidence":0.9}
- "Chest pain and I cannot breathe" -> {"route":"emergency_or_high_risk","confidence":0.99}
"""


def _chat_client() -> OpenAI:
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY is not set")
    base = (
        os.environ.get("OPENAI_CHAT_BASE_URL")
        or os.environ.get("OPENAI_BASE_URL")
        or "https://api.openai.com/v1"
    )
    return OpenAI(api_key=key, base_url=base)


def _llm_classify(question: str) -> tuple[ChatRoute, float] | None:
    model = os.environ.get("CHAT_ROUTER_MODEL", "gpt-4o-mini")
    try:
        client = _chat_client()
        resp = client.chat.completions.create(
            model=model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": _ROUTER_SYSTEM},
                {"role": "user", "content": question.strip()[:4000]},
            ],
        )
        raw = (resp.choices[0].message.content or "").strip()
        data = json.loads(raw)
        label = str(data.get("route", "")).strip()
        conf = float(data.get("confidence", 0))
        try:
            route = ChatRoute(label)
        except ValueError:
            return None
        return route, conf
    except Exception as e:
        logger.warning("router LLM failed: %s", e)
        return None


def classify_query(question: str) -> ClassificationResult:
    q = (question or "").strip()
    if not q:
        return ClassificationResult(route=ChatRoute.non_health, source="rules")

    if is_emergency_or_high_risk(q):
        return ClassificationResult(route=ChatRoute.emergency_or_high_risk, source="rules")

    if rules_non_health(q):
        return ClassificationResult(route=ChatRoute.non_health, source="rules")

    if rules_patient_specific(q):
        return ClassificationResult(route=ChatRoute.patient_specific_health, source="rules")

    if rules_general_health_hint(q):
        return ClassificationResult(route=ChatRoute.general_health, source="rules")

    llm = _llm_classify(q)
    if llm:
        route, conf = llm
        if conf < 0.5:
            if has_health_domain_term(q):
                return ClassificationResult(route=ChatRoute.general_health, source="fallback")
            return ClassificationResult(route=ChatRoute.non_health, source="fallback")
        return ClassificationResult(route=route, source="llm")

    # API missing / failure
    if has_health_domain_term(q):
        return ClassificationResult(route=ChatRoute.general_health, source="fallback")
    return ClassificationResult(route=ChatRoute.non_health, source="fallback")

"""Pooled short messages for refusals, emergency escalation, and insufficient records."""

from __future__ import annotations

import hashlib


_NON_HEALTH_REFUSALS = (
    "I'm here for health and wellness questions only — I can't help with that topic.",
    "That falls outside what this assistant is built for. Please ask a health-related question.",
    "I only answer health and medical education questions. Try rephrasing in that area.",
    "This chat is limited to health guidance. I won't answer unrelated requests.",
    "I can't assist with non-health topics. How can I help with something health-related?",
    "Designed for health questions only — happy to help if you ask about symptoms, labs, or wellness in general.",
    "I don't answer general knowledge or non-medical questions here. Ask me a health question instead.",
)

_EMERGENCY_MESSAGES = (
    "This could be a medical emergency. Call your local emergency number now or go to the nearest emergency department. "
    "If you are in Saudi Arabia, call 997 or seek urgent care immediately.",
    "Please seek urgent medical care right away — call emergency services or go to the ER. Do not wait for a chat reply.",
    "You may need emergency help. Contact emergency services immediately and follow their instructions.",
    "Stop and get urgent in-person care now. Chat is not for emergencies — please use emergency services.",
)

_INSUFFICIENT_RECORDS = (
    "Your question needs personal records, but there aren't enough saved labs or medications in your profile yet. "
    "Add a lab or medication, then ask again — or ask a general health question I can answer without your records.",
    "I don't have enough of your health data on file to answer that personally. Upload or save labs/meds, or rephrase as a general question.",
    "That question is about your own results, and I don't see sufficient records here. General guidance only: speak with your clinician about your case.",
)


def _pick_stable_variant(pool: tuple[str, ...], key: str) -> str:
    if not pool:
        return ""
    h = int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16)
    return pool[h % len(pool)]


def pick_non_health_refusal(question: str) -> str:
    return _pick_stable_variant(_NON_HEALTH_REFUSALS, f"nh:{question.strip()}")


def pick_emergency_message(question: str) -> str:
    return _pick_stable_variant(_EMERGENCY_MESSAGES, f"em:{question.strip()}")


def pick_insufficient_records_message(question: str) -> str:
    return _pick_stable_variant(_INSUFFICIENT_RECORDS, f"ir:{question.strip()}")

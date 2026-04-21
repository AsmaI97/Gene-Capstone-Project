"""Intent-aware health chat routing (selective RAG)."""

from app.services.health_chat.classifier import ChatRoute, ClassificationResult, classify_query
from app.services.health_chat.messages import (
    pick_emergency_message,
    pick_non_health_refusal,
    pick_insufficient_records_message,
)

__all__ = [
    "ChatRoute",
    "ClassificationResult",
    "classify_query",
    "pick_emergency_message",
    "pick_non_health_refusal",
    "pick_insufficient_records_message",
]

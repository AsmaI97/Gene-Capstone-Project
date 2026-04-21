"""Structured logging for chat routing (no extra PHI beyond query echo)."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("health_chat.routing")

_MAX_QUERY_LOG_LEN = 240


def log_routing_decision(
    *,
    user_query: str,
    route: str,
    retrieval_used: bool,
    response_type: str,
    classifier_source: str,
    extra: dict[str, Any] | None = None,
) -> None:
    q = (user_query or "").replace("\n", " ").strip()
    if len(q) > _MAX_QUERY_LOG_LEN:
        q = q[: _MAX_QUERY_LOG_LEN] + "…"
    payload = {
        "event": "chat_route",
        "user_query": q,
        "route": route,
        "retrieval_used": retrieval_used,
        "response_type": response_type,
        "classifier_source": classifier_source,
    }
    if extra:
        payload.update(extra)
    logger.info("%s", payload)

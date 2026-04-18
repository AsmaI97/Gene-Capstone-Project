"""
File: common.py
Purpose: Shared feature-layer helpers for auth API calls and insights triggers.
Used by: multiple `*_routes.py` modules to avoid duplicate helper logic.
"""

from __future__ import annotations

import json
import os
from typing import Optional
from urllib import error, parse, request

from fastapi import HTTPException

from app.pipeline.insights_pipeline import run_insights_pipeline


def supabase_auth_request(
    endpoint: str,
    payload: Optional[dict] = None,
    query: Optional[dict] = None,
    method: str = "POST",
    bearer_token: Optional[str] = None,
) -> dict:
    """
    Call Supabase Auth REST API directly to support refresh/password reset flows.
    """
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        raise HTTPException(status_code=500, detail="Supabase environment is not configured")

    query_str = ""
    if query:
        query_str = "?" + parse.urlencode(query)

    url = f"{supabase_url}/auth/v1/{endpoint}{query_str}"
    req_headers = {
        "apikey": supabase_key,
        "Authorization": f"Bearer {bearer_token or supabase_key}",
        "Content-Type": "application/json",
    }
    body = json.dumps(payload or {}).encode("utf-8") if method in ("POST", "PUT", "PATCH") else None

    req = request.Request(
        url=url,
        data=body,
        headers=req_headers,
        method=method,
    )
    try:
        with request.urlopen(req) as response:
            data = response.read().decode("utf-8")
            return json.loads(data) if data else {}
    except error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8")
        try:
            parsed = json.loads(err_body) if err_body else {}
            message = parsed.get("msg") or parsed.get("error_description") or parsed.get("error")
        except Exception:
            message = err_body
        raise HTTPException(status_code=http_err.code, detail=message or "Supabase auth error") from http_err
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Supabase auth request failed: {exc}") from exc


def trigger_insights_refresh(user_id: str, source: str) -> dict:
    """
    Unified helper for event-driven insights refresh on new data writes.
    """
    try:
        result = run_insights_pipeline(user_id, triggered_by=source)
        return {
            "ok": True,
            "saved": result.get("saved", 0),
            "raw": result.get("raw", 0),
            "skipped": result.get("error") == "insufficient_longitudinal_data",
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def recalculate_family_risk(user_id: str) -> dict:
    """
    Re-run current AI insights pipeline to refresh family-linked risk context.
    """
    return trigger_insights_refresh(user_id, source="family_update")

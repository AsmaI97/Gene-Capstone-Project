"""
File: doc_report_repo.py
Purpose: Data access layer for doctor report payload inputs.
Used by: `services/model4_doc_report/doc_report_service.py`.
"""

from __future__ import annotations

from app.repositories.data_repo import get_supabase


class ReportRepository:
    def __init__(self):
        self.sb = get_supabase()

    def get_user_profile(self, user_id: str) -> dict | None:
        res = self.sb.table("users").select("*").eq("id", user_id).limit(1).execute()
        return res.data[0] if res.data else None

    def get_active_conditions(self, user_id: str) -> list[dict]:
        try:
            res = (
                self.sb.table("conditions")
                .select("*")
                .eq("user_id", user_id)
                .eq("status", "active")
                .execute()
            )
            return res.data or []
        except Exception:
            return []

    def get_active_medications(self, user_id: str) -> list[dict]:
        res = (
            self.sb.table("medications")
            .select("*")
            .eq("user_id", user_id)
            .is_("end_date", "null")
            .order("start_date", desc=True)
            .execute()
        )
        return res.data or []

    def get_recent_lab_records(self, user_id: str, limit: int = 8) -> list[dict]:
        res = (
            self.sb.table("lab_records")
            .select("*")
            .eq("user_id", user_id)
            .order("test_date", desc=True)
            .limit(limit)
            .execute()
        )
        return res.data or []

    def get_family_history(self, user_id: str) -> list[dict]:
        res = (
            self.sb.table("family_conditions")
            .select("*")
            .eq("user_id", user_id)
            .execute()
        )
        return res.data or []

    def get_active_insights(self, user_id: str, limit: int = 10) -> list[dict]:
        res = (
            self.sb.table("insights")
            .select("*")
            .eq("user_id", user_id)
            .eq("is_dismissed", False)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return res.data or []

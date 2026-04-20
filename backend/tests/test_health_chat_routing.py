"""Unit tests for health chat routing (rules + pipeline branches; OpenAI mocked)."""

from __future__ import annotations

import os
import sys
import uuid
from unittest.mock import MagicMock, patch

import pytest

# Ensure `app` resolves when pytest collects from repo root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services.health_chat.classifier import ChatRoute, classify_query
from app.services.health_chat.emergency_detector import is_emergency_or_high_risk
from app.domain.schemas import LLMResponse, PatientContext, UserProfile, LabRecord, LabResult
from app.domain.models import LabStatus
from datetime import date


def test_emergency_chest_pain_rules():
    r = classify_query("I have chest pain and shortness of breath")
    assert r.route == ChatRoute.emergency_or_high_risk
    assert r.source == "rules"


def test_non_health_docker_rules():
    r = classify_query("explain docker containers to me")
    assert r.route == ChatRoute.non_health
    assert r.source == "rules"


def test_general_vitamin_rules():
    r = classify_query("What does vitamin D do?")
    assert r.route == ChatRoute.general_health
    assert r.source == "rules"


def test_patient_specific_labs_rules():
    r = classify_query("Summarize my lab results from last month")
    assert r.route == ChatRoute.patient_specific_health
    assert r.source == "rules"


def test_emergency_detector_ar():
    assert is_emergency_or_high_risk("ألم شديد في الصدر وضيق تنفس")


def _minimal_context(user_id: str = "u1") -> PatientContext:
    return PatientContext(
        user=UserProfile(id=user_id, name="Test", age=30, gender="male"),
        lab_records=[],
        medications=[],
    )


def _context_with_lab(user_id: str = "u1") -> PatientContext:
    lab = LabRecord(
        id="lab_1",
        lab_name="L",
        test_date=date(2024, 1, 1),
        test_type="CBC",
        results=[
            LabResult(
                parameter_name="Glucose",
                value=90,
                unit="mg/dL",
                reference_range_low=70,
                reference_range_high=100,
                status=LabStatus.normal,
            )
        ],
    )
    return PatientContext(
        user=UserProfile(id=user_id, name="Test", age=30, gender="male"),
        lab_records=[lab],
        medications=[],
    )


@patch("app.pipeline.chat_pipeline.classify_query")
@patch("app.pipeline.chat_pipeline.build_context")
@patch("app.pipeline.chat_pipeline.retrieve")
@patch("app.pipeline.chat_pipeline.ask")
@patch("app.pipeline.chat_pipeline._save_message")
def test_patient_path_calls_retrieve_when_records(
    mock_save,
    mock_ask,
    mock_retrieve,
    mock_build,
    mock_classify,
):
    mock_classify.return_value = MagicMock(
        route=ChatRoute.patient_specific_health, source="rules"
    )
    mock_build.return_value = _context_with_lab("user-a")
    mock_retrieve.return_value = [
        {"record_id": "lab_1", "record_type": "lab", "content": "Glucose=90", "similarity": 0.9}
    ]
    mock_ask.return_value = LLMResponse(
        response_text="بناءً على سجلاتك، القراءة ضمن المدى.",
        cited_record_ids=["lab_1"],
        findings=[],
        is_valid=True,
    )
    mock_save.return_value = "msg-id"

    from app.pipeline.chat_pipeline import run_chat_pipeline

    out = run_chat_pipeline("user-a", "What do my labs show?")
    assert out["route"] == "patient_specific_health"
    assert out["retrieval_used"] is True
    mock_retrieve.assert_called_once()
    mock_ask.assert_called_once()


@patch("app.pipeline.chat_pipeline.classify_query")
@patch("app.pipeline.chat_pipeline.build_context")
@patch("app.pipeline.chat_pipeline.retrieve")
@patch("app.pipeline.chat_pipeline.ask")
@patch("app.pipeline.chat_pipeline._save_message")
def test_general_path_skips_retrieve(
    mock_save,
    mock_ask,
    mock_retrieve,
    mock_build,
    mock_classify,
):
    mock_classify.return_value = MagicMock(route=ChatRoute.general_health, source="rules")
    mock_build.return_value = _minimal_context("user-b")
    mock_ask.return_value = LLMResponse(
        response_text="General info only.",
        cited_record_ids=[],
        findings=[],
        is_valid=True,
    )
    mock_save.return_value = "m2"

    from app.pipeline.chat_pipeline import run_chat_pipeline

    out = run_chat_pipeline("user-b", "What are symptoms of dehydration?")
    assert out["route"] == "general_health"
    assert out["retrieval_used"] is False
    mock_retrieve.assert_not_called()
    mock_ask.assert_called_once()
    call_kw = mock_ask.call_args.kwargs
    assert call_kw.get("answer_mode") == "general_health"


@patch("app.pipeline.chat_pipeline.classify_query")
@patch("app.pipeline.chat_pipeline.build_context")
@patch("app.pipeline.chat_pipeline._save_message")
def test_non_health_no_llm_no_retrieve(mock_save, mock_build, mock_classify):
    mock_classify.return_value = MagicMock(route=ChatRoute.non_health, source="rules")
    mock_build.return_value = _minimal_context()
    mock_save.return_value = "m"

    from app.pipeline.chat_pipeline import run_chat_pipeline

    with patch("app.pipeline.chat_pipeline.retrieve") as mock_retrieve, patch(
        "app.pipeline.chat_pipeline.ask"
    ) as mock_ask:
        out = run_chat_pipeline(str(uuid.uuid4()), "write me a poem about cats")
    mock_retrieve.assert_not_called()
    mock_ask.assert_not_called()
    assert out["response_type"] == "non_health_refusal"


@patch("app.pipeline.chat_pipeline.classify_query")
@patch("app.pipeline.chat_pipeline.build_context")
@patch("app.pipeline.chat_pipeline._save_message")
def test_emergency_no_retrieve(mock_save, mock_build, mock_classify):
    mock_classify.return_value = MagicMock(
        route=ChatRoute.emergency_or_high_risk, source="rules"
    )
    mock_build.return_value = _minimal_context()
    mock_save.return_value = "m"

    from app.pipeline.chat_pipeline import run_chat_pipeline

    with patch("app.pipeline.chat_pipeline.retrieve") as mock_retrieve, patch(
        "app.pipeline.chat_pipeline.ask"
    ) as mock_ask:
        out = run_chat_pipeline(str(uuid.uuid4()), "I want to kill myself")
    mock_retrieve.assert_not_called()
    mock_ask.assert_not_called()
    assert out["response_type"] == "emergency_escalation"
    assert "urgent" in out["response_text"].lower() or "emergency" in out["response_text"].lower()


@patch("app.pipeline.chat_pipeline.classify_query")
@patch("app.pipeline.chat_pipeline.build_context")
@patch("app.pipeline.chat_pipeline._save_message")
def test_patient_insufficient_records(mock_save, mock_build, mock_classify):
    mock_classify.return_value = MagicMock(
        route=ChatRoute.patient_specific_health, source="rules"
    )
    mock_build.return_value = _minimal_context()  # no labs/meds
    mock_save.return_value = "m"

    from app.pipeline.chat_pipeline import run_chat_pipeline

    with patch("app.pipeline.chat_pipeline.retrieve") as mock_retrieve:
        out = run_chat_pipeline(str(uuid.uuid4()), "Summarize my labs")
    mock_retrieve.assert_not_called()
    assert out["response_type"] == "insufficient_records_for_patient"
    assert out["retrieval_used"] is False

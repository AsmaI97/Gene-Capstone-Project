"""
output_validator.py
===================
Validation layer for Model 2 chat responses.
Enforces:
1) No diagnostic language.
2) Mandatory citations.
3) Citation IDs must exist in current user context.
"""

from __future__ import annotations

from app.domain.schemas import LLMResponse, PatientContext

DIAGNOSTIC_PHRASES = [
    "عندك",
    "أنت مصاب",
    "تعاني من",
    "مريض بـ",
    "تم تشخيصك",
    "you have",
    "you are diagnosed",
    "you suffer from",
]


def validate_chat_response(response: LLMResponse, context: PatientContext) -> tuple[bool, str | None]:
    text = (response.response_text or "").lower()
    for phrase in DIAGNOSTIC_PHRASES:
        if phrase.lower() in text:
            return False, f"diagnostic_language:{phrase}"

    if not _has_any_citation(response):
        return False, "missing_citations"

    invalid = _find_invalid_citation_ids(response, context)
    if invalid:
        return False, f"invalid_citations:{','.join(invalid)}"

    return True, None


def _has_any_citation(response: LLMResponse) -> bool:
    if response.cited_record_ids:
        return True
    for finding in response.findings:
        if finding.evidence_record_ids or finding.evidence_med_ids or finding.evidence_family_ids:
            return True
    return False


def _find_invalid_citation_ids(response: LLMResponse, context: PatientContext) -> list[str]:
    valid_ids = (
        {rec.id for rec in context.lab_records}
        | {med.id for med in context.medications}
        | {fam.id for fam in context.family_conditions}
    )

    cited = set(response.cited_record_ids)
    for finding in response.findings:
        cited.update(finding.evidence_record_ids)
        cited.update(finding.evidence_med_ids)
        cited.update(finding.evidence_family_ids)

    return sorted([cid for cid in cited if cid not in valid_ids])

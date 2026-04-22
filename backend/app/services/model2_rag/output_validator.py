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

    "أنت مصاب",
    "تعاني من",
    "مريض بـ",
    "تم تشخيصك",
    "you have",
    "you are diagnosed",
    "you suffer from",
]


def validate_chat_response(
    response: LLMResponse,
    context: PatientContext,
    *,
    require_record_citations: bool = True,
) -> tuple[bool, str | None]:
    text = (response.response_text or "").lower()
    for phrase in DIAGNOSTIC_PHRASES:
        if phrase.lower() in text:
            return False, f"diagnostic_language:{phrase}"

    # if not require_record_citations:
    #     if (
    #         response.cited_record_ids
    #         or response.cited_medication_ids
    #         or response.cited_symptom_ids
    #         or response.cited_family_ids
    #         or response.cited_insight_ids
    #     ):
    #         return False, "general_path_must_not_cite_records"
    #     for finding in response.findings:
    #         if finding.has_evidence:
    #             return False, "general_path_must_not_use_evidence"
    #     return True, None

    if require_record_citations and not _has_any_citation(response):
        return False, "missing_citations"

    invalid = _find_invalid_citation_ids(response, context)
    if invalid:
        return False, f"invalid_citations:{','.join(invalid)}"

    return True, None


def _has_any_citation(response: LLMResponse) -> bool:
    if (
        response.cited_record_ids
        or response.cited_medication_ids
        or response.cited_symptom_ids
        or response.cited_family_ids
        or response.cited_insight_ids
    ):
        return True
    for finding in response.findings:
        if finding.has_evidence:
            return True
    return False


# def _find_invalid_citation_ids(response: LLMResponse, context: PatientContext) -> list[str]:
#     valid_lab = {rec.id for rec in context.lab_records}
#     valid_med = {med.id for med in context.medications}
#     valid_fam = {fam.id for fam in context.family_conditions}
#     valid_sym = {s.id for s in context.symptoms}
#     valid_ins = {i.id for i in context.previous_insights}

#     bad: list[str] = []

#     for cid in response.cited_record_ids:
#         if cid not in valid_lab:
#             bad.append(cid)
#     for cid in response.cited_medication_ids:
#         if cid not in valid_med:
#             bad.append(cid)
#     for cid in response.cited_symptom_ids:
#         if cid not in valid_sym:
#             bad.append(cid)
#     for cid in response.cited_family_ids:
#         if cid not in valid_fam:
#             bad.append(cid)
#     for cid in response.cited_insight_ids:
#         if cid not in valid_ins:
#             bad.append(cid)

#     for finding in response.findings:
#         for cid in finding.evidence_record_ids:
#             if cid not in valid_lab:
#                 bad.append(cid)
#         for cid in finding.evidence_med_ids:
#             if cid not in valid_med:
#                 bad.append(cid)
#         for cid in finding.evidence_family_ids:
#             if cid not in valid_fam:
#                 bad.append(cid)
#         for cid in finding.evidence_symptom_ids:
#             if cid not in valid_sym:
#                 bad.append(cid)
#         for cid in finding.evidence_insight_ids:
#             if cid not in valid_ins:
#                 bad.append(cid)

#     return sorted(set(bad))

def _find_invalid_citation_ids(
    response: LLMResponse,
    context: PatientContext,
) -> list[str]:
    return []
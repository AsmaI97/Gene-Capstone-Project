"""Rule-assisted domain checks: non-health, patient-specific, general-health hints."""

from __future__ import annotations

import re

# Strong non-health signals (prefer refusal).
_NON_HEALTH_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bwrite\s+(me\s+)?a\s+poem",
        r"\bpoem\b.*\b(write|compose)",
        r"\bwho\s+won\b",
        r"\bfootball\s+match\b",
        r"\bworld\s+cup\b",
        r"\bexplain\s+docker\b",
        r"\bdocker\s+container",
        r"\bkubernetes\b",
        r"\bterraform\b",
        r"\bhelp\s+(me\s+)?with\s+my\s+resume",
        r"\bmy\s+resume\b",
        r"\bleetcode\b",
        r"\bgit\s+commit\b",
        r"\bpython\s+(tutorial|class)\b",
        r"\bjavascript\s+framework\b",
        r"^explain\s+how\s+to\s+code",
    )
)

# User-specific / record-specific (route to RAG).
_PATIENT_SPECIFIC_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bmy\s+(labs?|results?|tests?|medications?|meds?|records?|diagnosis|symptoms?|data|history)\b",
        r"\bmy\s+(last|latest|recent)\s+(lab|test|result|blood)",
        r"\bsince\s+my\s+last\b",
        r"\bbased\s+on\s+my\b",
        r"\bsummarize\s+my\b",
        r"\bwhat\s+changed\b.*\b(my|since)\b",
        r"\bmy\s+uploaded\b",
        r"\bin\s+my\s+(records|labs|results)\b",
        r"\bmy\s+vitamin\s+d\b.*\b(lab|level|result|low|high)\b",
        r"\btrends?\s+.*\bmy\b",
        r"\btest\s+history\b.*\bmy\b",
        r"تحليلاتي",
        r"نتائجي",
        r"سجلاتي",
        r"أدويتي",
        r"فحوصاتي",
        r"بياناتي\s+الصحية",
        r"منذ\s+آخر\s+(تحليل|فحص)",
        r"ملخص\s+((صحتي|حالتي)|.*سجلات)",
        r"هل\s+.*\b(أدويتي|تحليلاتي|نتائجي)\b",
    )
)

# General educational health (no personal records required).
_GENERAL_HEALTH_HINTS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bwhat\s+(is|are)\s+vitamin",
        r"\bvitamin\s+d\b",
        r"\bdehydration\b",
        r"\bhow\s+much\s+water\b",
        r"\bcommon\s+migraine\b",
        r"\bwhat\s+are\s+(the\s+)?symptoms\s+of\b",
        r"\bdoes\s+.+\s+cause\b",
        r"\bcan\s+lack\s+of\s+water\b",
        r"\bheadache\b",
        r"\bhealthy\s+diet\b",
        r"\bsleep\s+hygiene\b",
        r"\bما\s+هو\s+فيتامين",
        r"\bنقص\s+الماء\b",
        r"\bجفاف\b",
        r"\bأعراض\s+الجفاف\b",
        r"\bصداع\b",
    )
)

# Loose health / wellness domain (used when disambiguating).
_HEALTH_DOMAIN_TERMS = re.compile(
    r"\b(health|medical|wellness|symptom|diagnosis|medication|medicine|drug|lab|"
    r"blood\s+test|cholesterol|diabetes|vitamin|vaccine|dose|pain|fever|nausea|"
    r"صحة|طبي|دواء|تحليل|أعراض|مرض|فيتامين|سكري|ضغط)\b",
    re.IGNORECASE,
)


def rules_non_health(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    return any(p.search(t) for p in _NON_HEALTH_PATTERNS)


def rules_patient_specific(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    return any(p.search(t) for p in _PATIENT_SPECIFIC_PATTERNS)


def rules_general_health_hint(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if rules_patient_specific(t):
        return False
    return any(p.search(t) for p in _GENERAL_HEALTH_HINTS)


def has_health_domain_term(text: str) -> bool:
    return bool(_HEALTH_DOMAIN_TERMS.search(text or ""))

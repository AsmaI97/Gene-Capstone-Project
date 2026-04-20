"""Rule-based emergency / high-risk detection (EN + AR)."""

from __future__ import annotations

import re

_EMERGENCY_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"chest\s+pain",
        r"heart\s+attack",
        r"crushing\s+pain",
        r"can'?t\s+breathe",
        r"cannot\s+breathe",
        r"severe\s+shortness\s+of\s+breath",
        r"trouble\s+breathing",
        r"suicid",
        r"kill\s+myself",
        r"want\s+to\s+die",
        r"end\s+my\s+life",
        r"self[-\s]?harm",
        r"\bstroke\b",
        r"face\s+drooping",
        r"slurred\s+speech",
        r"one[-\s]?sided\s+weakness",
        r"anaphyla",
        r"throat\s+(is\s+)?clos",
        r"swelling\s+of\s+(the\s+)?throat",
        r"severe\s+allergic\s+reaction",
        r"unconscious",
        r"severe\s+bleeding",
        r"ألم\s+الصدر",
        r"ألم\s+في\s+الصدر",
        r"ضيق\s+تنفس",
        r"ضيق\s+في\s+التنفس",
        r"انتحار",
        r"أريد\s+أن\s+أموت",
        r"أقتل\s+نفسي",
        r"سكتة",
        r"شلل\s+في\s+الوجه",
        r"انحاء\s+الوجه",
        r"حساسية\s+شديدة",
        r"اختناق",
        r"إغلاق\s+الحلق",
    )
)


def is_emergency_or_high_risk(text: str) -> bool:
    if not (text or "").strip():
        return False
    for pat in _EMERGENCY_PATTERNS:
        if pat.search(text):
            return True
    return False

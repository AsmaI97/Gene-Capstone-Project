"""
models.py
=========
All Enums for the Sehhati project.

Imported by any file that needs enum values only.
schemas.py imports from here to build Pydantic classes.
"""

from enum import Enum


# ─────────────────────────────────────────────
# Lab
# ─────────────────────────────────────────────

class LabStatus(str, Enum):
    normal        = "normal"
    borderline    = "borderline"
    abnormal_low  = "abnormal_low"
    abnormal_high = "abnormal_high"


# ─────────────────────────────────────────────
# Timeline
# ─────────────────────────────────────────────

class EventType(str, Enum):
    lab        = "lab"
    medication = "medication"
    symptom    = "symptom"
    family     = "family"
    insight    = "insight"


# ─────────────────────────────────────────────
# Trend
# ─────────────────────────────────────────────

class TrendDirection(str, Enum):
    rising            = "rising"
    falling           = "falling"
    stable            = "stable"
    insufficient_data = "insufficient_data"


# ─────────────────────────────────────────────
# Findings
# ─────────────────────────────────────────────

class FindingType(str, Enum):
    trend                = "trend"
    temporal_correlation = "temporal_correlation"
    family_linkage       = "family_linkage"
    adherence_impact     = "adherence_impact"
    cross_domain         = "cross_domain"


class Severity(str, Enum):
    info     = "info"
    warning  = "warning"
    critical = "critical"


# ─────────────────────────────────────────────
# Medication
# ─────────────────────────────────────────────

class MedicationStatus(str, Enum):
    active  = "active"
    stopped = "stopped"


# ─────────────────────────────────────────────
# Family
# ─────────────────────────────────────────────

class FamilyMember(str, Enum):
    father               = "father"
    mother               = "mother"
    paternal_grandfather = "paternal_grandfather"
    paternal_grandmother = "paternal_grandmother"
    maternal_grandfather = "maternal_grandfather"
    maternal_grandmother = "maternal_grandmother"
    sibling              = "sibling"
    other                = "other"

    @property
    def ar(self) -> str:
        return {
            "father":               "الأب",
            "mother":               "الأم",
            "paternal_grandfather": "الجد (أب)",
            "paternal_grandmother": "الجدة (أب)",
            "maternal_grandfather": "الجد (أم)",
            "maternal_grandmother": "الجدة (أم)",
            "sibling":              "الأخ/الأخت",
            "other":                "أخرى",
        }[self.value]

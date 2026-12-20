"""Re-export: wire-format guards live in the CoachEngine kernel."""

from coach_engine.schema import (
    FEEDBACK_TYPES,
    SchemaError,
    line,
    normalize_debrief,
    normalize_review,
    normalize_teach,
    normalize_turn,
)

__all__ = [
    "FEEDBACK_TYPES",
    "SchemaError",
    "line",
    "normalize_debrief",
    "normalize_review",
    "normalize_teach",
    "normalize_turn",
]

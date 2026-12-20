"""Re-export: the closed action registry lives in the CoachEngine kernel."""

from coach_engine.tools import REGISTRY, run_actions

__all__ = ["REGISTRY", "run_actions"]

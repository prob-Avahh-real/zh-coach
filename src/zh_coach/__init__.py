"""zh-coach: a conversational Mandarin coach for foreigners.

Public surface kept intentionally small: `Coach` is the product adapter over
CoachEngine, `LLM` the only LLM network boundary, `Store` the only disk
boundary. Speech goes through the CoachEngine plugin port.
"""

from coach_engine import PROTOCOL_ID, CoachEngine

from .coach import Coach
from .config import Settings
from .llm import LLM
from .scenario import ScenarioBook
from .store import Store

__all__ = ["Coach", "CoachEngine", "PROTOCOL_ID", "Settings", "LLM", "ScenarioBook", "Store"]
__version__ = "0.2.0"

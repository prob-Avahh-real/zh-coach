"""zh-coach: a conversational Mandarin coach for foreigners.

Public surface kept intentionally small: `Coach` is the orchestrator,
`LLM` the only network boundary, `Store` the only disk boundary.
"""

from .coach import Coach
from .config import Settings
from .llm import LLM
from .scenario import ScenarioBook
from .store import Store

__all__ = ["Coach", "Settings", "LLM", "ScenarioBook", "Store"]
__version__ = "0.1.0"

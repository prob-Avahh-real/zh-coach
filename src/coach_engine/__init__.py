"""CoachEngine: reusable scene briefing, role-play, correction, and SRS kernel.

zh-coach is the flagship consumer. Other coaches should import this package
rather than copying the lesson state machine.
"""

from .engine import CoachEngine
from .errors import CoachError
from .protocol import PROTOCOL_ID
from .speech import FakeSpeechPlugin, HttpTtsPlugin, NullSpeechPlugin, plugin_from_url

__all__ = [
    "CoachEngine",
    "CoachError",
    "FakeSpeechPlugin",
    "HttpTtsPlugin",
    "NullSpeechPlugin",
    "PROTOCOL_ID",
    "plugin_from_url",
]
__version__ = "0.2.0"

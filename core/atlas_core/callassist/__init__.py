"""Atlas's call assistant: answers a call for the person, finds out who is calling and why, and hands over.

The conversation (``brain``) knows nothing about telephones. A phone line (``lines``) only carries audio and
call control. Today the only line is ``SimulatedLine``: the app's microphone plays the caller, so the whole
experience can be built and tuned for free. A real line (a cloud number with forwarding) can be added later as
another ``CallLine`` without touching the conversation engine.
"""

from .brain import Assessment, CallBrain, Turn
from .desk import SCENARIOS, CallDesk, CallError
from .lines import CallLine, SimulatedLine

__all__ = ["SCENARIOS", "Assessment", "CallBrain", "CallDesk", "CallError", "CallLine", "SimulatedLine", "Turn"]

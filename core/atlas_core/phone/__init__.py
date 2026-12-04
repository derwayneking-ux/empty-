"""Real phone calls through Microsoft Phone Link (see service.py). Call practice lives in callassist/."""

from .driver import Snapshot, classify, default_driver
from .numbers import NumberError, normalise, pretty, same
from .service import AUDIO, PhoneError, PhoneService

__all__ = ["AUDIO", "NumberError", "PhoneError", "PhoneService", "Snapshot", "classify", "default_driver", "normalise", "pretty", "same"]

"""Computer control: perception (windows, accessibility, screenshots, OCR) and verified actions."""

from .apps import AppEntry, AppRegistry
from .base import Capabilities, ComputerError, Element, Monitor, Screenshot, Unsupported, Window
from .controller import ActionResult, ComputerController, diff_elements

__all__ = [
    "ActionResult", "AppEntry", "AppRegistry", "Capabilities", "ComputerController", "ComputerError",
    "Element", "Monitor", "Screenshot", "Unsupported", "Window", "diff_elements",
]

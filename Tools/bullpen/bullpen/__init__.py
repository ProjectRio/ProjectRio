"""Bullpen: drive the Project Rio client headless, for tests and agents."""

from .client import Bullpen, BullpenError

__all__ = ["Bullpen", "BullpenError"]

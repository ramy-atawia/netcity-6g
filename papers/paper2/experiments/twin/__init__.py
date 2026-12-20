"""Pinned TE-NDT twin. Every alternative imports this package."""

from .campaign import run_scenario
from .model import Twin

__all__ = ["Twin", "run_scenario"]

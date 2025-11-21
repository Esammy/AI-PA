"""
Coordinators package - Intelligent routing layer for agent selection.

Coordinators use LLM-based intent classification to route user messages
to the appropriate agent. Each system (public/boss) has its own coordinator.
"""
from .base_coordinator import BaseCoordinator
from .public_coordinator import PublicCoordinator
from .boss_coordinator import BossCoordinator

__all__ = [
    'BaseCoordinator',
    'PublicCoordinator',
    'BossCoordinator',
]


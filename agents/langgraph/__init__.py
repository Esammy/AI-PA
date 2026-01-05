"""
LangGraph-based Boss Chat Agent System.

This module implements a LangGraph workflow for the boss chat agent with
6 specialized agents that work together to handle various tasks.
"""

from .graph import create_boss_chat_graph, BossChatGraph
from .state import BossChatState, initialize_state, validate_state

__all__ = [
    "create_boss_chat_graph",
    "BossChatGraph",
    "BossChatState",
    "initialize_state",
    "validate_state",
]




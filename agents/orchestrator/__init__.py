"""
Orchestrator Package - Central coordinator for all agents.

This package contains the orchestrator implementation split into modules:
- core: Main Orchestrator class
- planning: LLM planning logic
- execution: Agent execution logic
- policy: Policy enforcement
- formatters: Response formatting

For backward compatibility, the main Orchestrator class is exported from this module.
"""
from .core import Orchestrator

__all__ = ['Orchestrator']


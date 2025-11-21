"""
Agent Factory - Creates and manages agent instances.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from .base_agent import BaseAgent
from .chat_agent import ChatAgent
from .calendar_agent import CalendarAgent
from .email_agent import EmailAgent
from .reporting_agent import ReportingAgent
from .public_chat_agent import PublicChatAgent
from .boss_chat_agent import BossChatAgent

logger = logging.getLogger(__name__)


class AgentFactory:
    """Factory for creating agent instances."""

    _agent_classes = {
        "chat": ChatAgent,
        "calendar": CalendarAgent,
        "email": EmailAgent,
        "reporting": ReportingAgent,
        "public_chat_agent": PublicChatAgent,
        "boss_chat_agent": BossChatAgent,
    }

    @classmethod
    def create_agent(cls, agent_name: str, tenant, **kwargs) -> BaseAgent:
        """
        Create an agent instance.
        
        Args:
            agent_name: Name of the agent (chat, calendar, email, etc.)
            tenant: Tenant instance
            **kwargs: Agent-specific configuration
        
        Returns:
            Agent instance
        """
        agent_class = cls._agent_classes.get(agent_name.lower())
        
        if not agent_class:
            raise ValueError(f"Unknown agent: {agent_name}")
        
        return agent_class(tenant=tenant, **kwargs)

    @classmethod
    def get_available_agents(cls) -> list[str]:
        """Get list of available agent names."""
        return list(cls._agent_classes.keys())


"""
Boss Coordinator - DEPRECATED.

This coordinator has been replaced by the LangGraph-based workflow system.
See agents/langgraph/ for the new architecture.

DEPRECATED: This class is kept for backward compatibility only.
New code should use agents.langgraph.graph.create_boss_chat_graph() instead.
"""
from __future__ import annotations

import logging
import warnings
from typing import Dict

from .base_coordinator import BaseCoordinator

logger = logging.getLogger(__name__)

warnings.warn(
    "BossCoordinator is deprecated. Use agents.langgraph.graph.create_boss_chat_graph() instead.",
    DeprecationWarning,
    stacklevel=2
)


class BossCoordinator(BaseCoordinator):
    """
    Boss Coordinator for executive interactions.
    
    Routes messages from the boss managing their schedule and business.
    Enforces boss access level (full permissions).
    
    Current agents:
    - boss_chat_agent: Handles calendar queries and schedule management
    
    Future agents:
    - analytics_agent: Provides reports, insights, and metrics
    - admin_agent: Manages users, settings, and configuration
    - strategy_agent: Provides recommendations and planning assistance
    - task_agent: Manages todos, reminders, and action items
    """
    
    def get_available_agents(self) -> Dict[str, str]:
        """
        Get available agents for boss system.
        
        Returns:
            Dict mapping agent names to descriptions
        """
        return {
            "boss_chat_agent": (
                "Handles calendar queries and schedule management for the boss. "
                "Can list meetings, check availability, get meeting details, and answer questions about the schedule. "
                "Use this for: 'How many meetings today?', 'What's on my calendar?', 'Am I free at 2pm?', "
                "'Show me tomorrow's schedule', 'What meetings do I have this week?'"
            ),
            # Future agents:
            # "analytics_agent": "Provides reports, insights, metrics, and data analysis",
            # "admin_agent": "Manages users, settings, permissions, and system configuration",
            # "strategy_agent": "Provides recommendations, planning assistance, and strategic insights",
            # "task_agent": "Manages todos, reminders, action items, and task tracking",
        }
    
    def get_system_prompt(self) -> str:
        """
        Get system prompt for intent classification.
        
        Returns:
            System prompt for LLM routing
        """
        boss_name = self.tenant.name or "Boss"
        
        return f"""You are a routing coordinator for {boss_name}'s personal AI assistant.

Your job is to analyze {boss_name}'s messages and route them to the appropriate specialized agent.

Context:
- {boss_name} is the executive/boss managing their own schedule
- Messages may be about calendar, meetings, schedule, analytics, tasks, etc.
- You must classify the intent and select the best agent to handle the request

Available intents and routing:
- Calendar queries (meetings, schedule, availability) → boss_chat_agent
- Schedule questions ("How many meetings?", "What's on my calendar?") → boss_chat_agent
- Availability checks ("Am I free at...?") → boss_chat_agent
- Meeting details ("What's my next meeting?") → boss_chat_agent

Guidelines:
- Be precise in intent classification
- Route calendar/schedule queries to boss_chat_agent
- When in doubt about calendar-related queries → boss_chat_agent
- Provide clear reasoning for your routing decision

Be accurate and consistent in your routing decisions."""
    
    def route(
        self,
        message: str,
        conversation_id: str | None = None,
        **kwargs
    ) -> Dict[str, any]:
        """
        Route message for boss system.
        
        Args:
            message: Boss's message
            conversation_id: Optional conversation ID
            **kwargs: Additional context
        
        Returns:
            Dict with agent response
        """
        # Add boss-specific context
        kwargs["agent_role"] = "boss_assistant"
        kwargs["access_level"] = "boss"
        
        # Call parent route method
        result = super().route(message, conversation_id, **kwargs)
        
        # Log routing decision
        if result.get("success"):
            self._log_routing(
                message=message,
                intent=result.get("intent", "unknown"),
                agent=result.get("agent", "unknown"),
                reasoning=result.get("reasoning", ""),
                success=True
            )
        
        return result
    
    def _execute_agent(
        self,
        agent_name: str,
        message: str,
        conversation_id: str | None = None,
        intent: str | None = None,
        **kwargs
    ) -> Dict[str, any]:
        """
        Execute agent with boss access level.
        
        Overrides parent to call BossChatAgent directly (NEW ARCHITECTURE).
        """
        try:
            from agents.boss_chat_agent import BossChatAgent
            
            # Create BossChatAgent instance
            agent = BossChatAgent(
                tenant=self.tenant,
                conversation_id=conversation_id
            )
            
            # Execute agent directly (bypassing orchestrator)
            result = agent.execute({
                "message": message,
                "intent": intent,
                **kwargs
            })
            
            # Return result in coordinator format
            return {
                "success": result.get("success", False),
                "response": result.get("response"),
                "conversation_id": result.get("conversation_id"),
                "needs_more_info": result.get("needs_more_info", False),
                "agent_results": result.get("tool_results", {}),  # BossChatAgent returns tool_results
                "error": result.get("error"),
            }
            
        except Exception as e:
            logger.error(f"Boss agent execution error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "response": (
                    "I encountered an error processing your request. "
                    "Please try again or check the logs for details."
                ),
            }


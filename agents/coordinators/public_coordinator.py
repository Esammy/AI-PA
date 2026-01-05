"""
Public Coordinator - DEPRECATED.

This coordinator has been replaced by direct PublicChatAgent usage.
See agents/views.py PublicChatView for the new implementation.

DEPRECATED: This class is kept for backward compatibility only.
New code should use PublicChatAgent directly.
"""
from __future__ import annotations

import logging
import warnings
from typing import Dict

from .base_coordinator import BaseCoordinator

logger = logging.getLogger(__name__)

warnings.warn(
    "PublicCoordinator is deprecated. Use PublicChatAgent directly instead.",
    DeprecationWarning,
    stacklevel=2
)


class PublicCoordinator(BaseCoordinator):
    """
    Public Coordinator for external user interactions.
    
    Routes messages from people trying to book meetings with the boss.
    Enforces public access level (limited permissions).
    
    Current agents:
    - public_chat_agent: Handles conversations and meeting bookings
    
    Future agents:
    - faq_agent: Answers frequently asked questions
    - support_agent: Handles issues and complaints
    """
    
    def get_available_agents(self) -> Dict[str, str]:
        """
        Get available agents for public system.
        
        Returns:
            Dict mapping agent names to descriptions
        """
        return {
            "public_chat_agent": (
                "Handles conversations with people trying to book meetings. "
                "Can check availability, gather booking information, and schedule meetings. "
                "Use this for: booking requests, availability queries, meeting scheduling."
            ),
            # Future agents:
            # "faq_agent": "Answers frequently asked questions about booking process, availability, etc.",
            # "support_agent": "Handles issues, complaints, and special requests",
        }
    
    def get_system_prompt(self) -> str:
        """
        Get system prompt for intent classification.
        
        Returns:
            System prompt for LLM routing
        """
        boss_name = self.tenant.name or "the executive"
        
        return f"""You are a routing coordinator for {boss_name}'s AI assistant.

            Your job is to analyze incoming messages from external users and route them to the appropriate agent.

            Context:
            - Users are trying to book meetings with {boss_name}
            - Users may ask about availability, booking process, or meeting details
            - You must classify the intent and select the best agent to handle the request

            Guidelines:
            - For booking requests or availability questions → public_chat_agent
            - For general questions about the booking process → public_chat_agent
            - When in doubt → public_chat_agent

            Be accurate and consistent in your routing decisions."""
    
    def route(
        self,
        message: str,
        conversation_id: str | None = None,
        **kwargs
    ) -> Dict[str, any]:
        """
        Route message for public system.
        
        Args:
            message: User's message
            conversation_id: Optional conversation ID
            **kwargs: Additional context
        
        Returns:
            Dict with agent response
        """
        # Add public-specific context
        kwargs["agent_role"] = "public_assistant"
        kwargs["access_level"] = "public"
        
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
        Execute agent with public access level.
        
        Overrides parent to call PublicChatAgent directly (NEW ARCHITECTURE).
        """
        try:
            from agents.public_chat_agent import PublicChatAgent
            
            # Create PublicChatAgent instance
            agent = PublicChatAgent(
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
                "agent_results": result.get("agent_results", {}),
                "error": result.get("error"),
            }
            
        except Exception as e:
            logger.error(f"Public agent execution error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "response": (
                    "I apologize, but I encountered an error processing your request. "
                    "Please try again or contact support if the issue persists."
                ),
            }


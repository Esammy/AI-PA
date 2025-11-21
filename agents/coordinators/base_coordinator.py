"""
Base Coordinator - Base class for all coordinators.

Coordinators are intelligent routers that classify user intent and
route messages to the appropriate agent.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Dict, List

from django.utils import timezone

from llm.factory import LLMProviderFactory

logger = logging.getLogger(__name__)


class BaseCoordinator:
    """
    Base Coordinator class for intelligent message routing.
    
    Coordinators analyze user messages, classify intent, and route to
    the appropriate agent. Each coordinator serves a specific system
    (public or boss) with its own set of available agents.
    """
    
    def __init__(self, tenant):
        """
        Initialize coordinator.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
        self.request_id = None
    
    def get_available_agents(self) -> Dict[str, str]:
        """
        Get available agents for this coordinator.
        
        Must be implemented by subclasses.
        
        Returns:
            Dict mapping agent names to descriptions
            Example: {
                "chat_agent": "Handles conversations and meeting bookings",
                "faq_agent": "Answers frequently asked questions"
            }
        """
        raise NotImplementedError("Subclasses must implement get_available_agents()")
    
    def get_system_prompt(self) -> str:
        """
        Get system prompt for intent classification.
        
        Must be implemented by subclasses.
        
        Returns:
            System prompt string for LLM
        """
        raise NotImplementedError("Subclasses must implement get_system_prompt()")
    
    def route(
        self,
        message: str,
        conversation_id: str | None = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Route a user message to the appropriate agent.
        
        Args:
            message: User's message text
            conversation_id: Optional conversation ID to continue
            **kwargs: Additional context
        
        Returns:
            Dict with agent response and metadata
        """
        self.request_id = str(uuid.uuid4())
        
        logger.info(f"[{self.request_id}] Coordinator routing message: {message[:50]}...")
        
        try:
            # Step 1: Classify intent
            intent_result = self._classify_intent(message, conversation_id)
            
            if not intent_result.get("success"):
                return {
                    "success": False,
                    "request_id": self.request_id,
                    "error": "Intent classification failed",
                    "message": intent_result.get("error", "Unknown error"),
                }
            
            intent = intent_result.get("intent", "general")
            selected_agent = intent_result.get("agent")
            reasoning = intent_result.get("reasoning", "")
            
            logger.info(
                f"[{self.request_id}] Intent: {intent}, "
                f"Agent: {selected_agent}, "
                f"Reasoning: {reasoning}"
            )
            
            # Step 2: Execute selected agent
            agent_result = self._execute_agent(
                agent_name=selected_agent,
                message=message,
                conversation_id=conversation_id,
                intent=intent,
                **kwargs
            )
            
            # Step 3: Return result with metadata
            return {
                "success": agent_result.get("success", True),
                "request_id": self.request_id,
                "intent": intent,
                "agent": selected_agent,
                "reasoning": reasoning,
                "response": agent_result.get("response"),
                "conversation_id": agent_result.get("conversation_id", conversation_id),
                "needs_more_info": agent_result.get("needs_more_info", False),
                "agent_results": agent_result.get("agent_results", {}),
                "error": agent_result.get("error"),
            }
            
        except Exception as e:
            logger.error(f"[{self.request_id}] Coordinator error: {e}", exc_info=True)
            return {
                "success": False,
                "request_id": self.request_id,
                "error": str(e),
                "message": "Failed to route message",
            }
    
    def _classify_intent(
        self,
        message: str,
        conversation_id: str | None = None
    ) -> Dict[str, Any]:
        """
        Classify user intent using LLM.
        
        Args:
            message: User's message
            conversation_id: Optional conversation ID for context
        
        Returns:
            Dict with intent, agent, and reasoning
        """
        try:
            available_agents = self.get_available_agents()
            
            # Build agent descriptions for prompt
            agent_descriptions = "\n".join([
                f"- {name}: {desc}"
                for name, desc in available_agents.items()
            ])
            
            # Build classification prompt
            classification_prompt = f"""Analyze this user message and determine the intent and which agent should handle it.

User message: "{message}"

Available agents:
{agent_descriptions}

Respond with JSON in this exact format:
{{
    "intent": "brief_intent_description",
    "agent": "agent_name",
    "reasoning": "why this agent was selected"
}}

The agent name MUST be one of: {', '.join(available_agents.keys())}"""
            
            system_prompt = self.get_system_prompt()
            
            # Get LLM response
            llm_response = LLMProviderFactory.generate_with_tracking(
                prompt=classification_prompt,
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.3,  # Lower temperature for consistent routing
            )
            
            # Parse JSON response
            response_text = llm_response.content.strip()
            
            # Extract JSON from response (handle markdown code blocks)
            json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
            if json_match:
                intent_data = json.loads(json_match.group())
            else:
                # Fallback: use default agent
                logger.warning(f"Could not parse intent from LLM response: {response_text}")
                default_agent = list(available_agents.keys())[0]
                intent_data = {
                    "intent": "general",
                    "agent": default_agent,
                    "reasoning": "Default routing due to parsing error"
                }
            
            # Validate agent name
            selected_agent = intent_data.get("agent")
            if selected_agent not in available_agents:
                logger.warning(
                    f"LLM selected invalid agent '{selected_agent}', "
                    f"using default"
                )
                selected_agent = list(available_agents.keys())[0]
                intent_data["agent"] = selected_agent
            
            return {
                "success": True,
                "intent": intent_data.get("intent", "general"),
                "agent": selected_agent,
                "reasoning": intent_data.get("reasoning", ""),
            }
            
        except Exception as e:
            logger.error(f"Intent classification error: {e}", exc_info=True)
            # Fallback to default agent
            default_agent = list(self.get_available_agents().keys())[0]
            return {
                "success": True,
                "intent": "general",
                "agent": default_agent,
                "reasoning": f"Fallback due to error: {str(e)}",
            }
    
    def _execute_agent(
        self,
        agent_name: str,
        message: str,
        conversation_id: str | None = None,
        intent: str | None = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Execute the selected agent.
        
        Args:
            agent_name: Name of agent to execute
            message: User's message
            conversation_id: Optional conversation ID
            intent: Classified intent
            **kwargs: Additional context
        
        Returns:
            Dict with agent response
        """
        try:
            from agents.factory import AgentFactory
            
            # Create agent
            agent = AgentFactory.create_agent(
                agent_name,
                tenant=self.tenant,
                conversation_id=conversation_id,
            )
            
            # Execute agent
            result = agent.execute({
                "message": message,
                "conversation_id": conversation_id,
                "intent": intent,
                **kwargs
            })
            
            return result
            
        except Exception as e:
            logger.error(f"Agent execution error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "response": "I encountered an error processing your request. Please try again.",
            }
    
    def _log_routing(
        self,
        message: str,
        intent: str,
        agent: str,
        reasoning: str,
        success: bool
    ):
        """
        Log routing decision for analytics.
        
        Args:
            message: User message
            intent: Classified intent
            agent: Selected agent
            reasoning: Routing reasoning
            success: Whether routing succeeded
        """
        try:
            from django.apps import apps
            AgentExecution = apps.get_model('tenancy', 'AgentExecution')
            
            AgentExecution.objects.create(
                tenant=self.tenant,
                name=f"Coordinator: {self.__class__.__name__}",
                agent_type="coordinator",
                status="completed" if success else "failed",
                correlation_id=self.request_id,
                input_payload={
                    "message": message[:200],  # Truncate for storage
                    "intent": intent,
                },
                output_payload={
                    "agent": agent,
                    "reasoning": reasoning,
                },
                started_at=timezone.now(),
                completed_at=timezone.now(),
            )
        except Exception as e:
            logger.warning(f"Failed to log routing: {e}")
    
    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(tenant={self.tenant.id})"


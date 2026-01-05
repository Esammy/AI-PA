"""
General Agent - Handles greetings and general queries.

Acts as fallback for unclear intents and handles general conversation.
"""
from __future__ import annotations

import logging
from typing import Dict, Any

from llm.factory import LLMProviderFactory
from .state import BossChatState, add_error_to_state
from .monitoring import track_agent_execution

logger = logging.getLogger(__name__)


class GeneralAgent:
    """
    General Agent for greetings and general queries.
    
    Responsibilities:
    - Handle greetings and small talk
    - Answer questions about assistant capabilities
    - Handle queries that don't fit other categories
    - Escalate to responder if can't handle
    """
    
    def __init__(self, tenant):
        """
        Initialize general agent.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
    
    def run(self, state: BossChatState) -> BossChatState:
        """
        Execute general agent.
        
        Args:
            state: Current state
        
        Returns:
            Updated state with general output
        """
        user_message = state.get("user_message", "")
        conversation_history = state.get("conversation_history", [])
        
        logger.info(f"General agent processing: {user_message[:100]}...")
        
        # Get metrics from state if available
        metrics = state.get("metadata", {}).get("metrics")
        
        try:
            # Track execution time
            if metrics:
                exec_context = track_agent_execution(metrics, "general_agent", state)
            else:
                from contextlib import nullcontext
                exec_context = nullcontext()
            
            with exec_context:
                # Attempt to handle the query
                result = self._handle_query(user_message, conversation_history)
                
                # Update state
                state["agent_outputs"]["general"] = result
                
                logger.info(f"General agent completed: handled={result.get('status') == 'handled'}")
            
            return state
        
        except Exception as e:
            logger.error(f"General agent error: {e}", exc_info=True)
            if metrics:
                metrics.log_error("general_agent", "execution_error", str(e), {"exception": e})
            state = add_error_to_state(state, "general_agent", str(e), "execution_error")
            state["agent_outputs"]["general"] = {
                "status": "escalated",
                "error": str(e),
            }
            return state
    
    def _handle_query(
        self,
        user_message: str,
        conversation_history: list,
    ) -> Dict[str, Any]:
        """
        Attempt to handle the query.
        
        Args:
            user_message: User's message
            conversation_history: Conversation history
        
        Returns:
            Result dict with status and response
        """
        # Build context
        context_lines = []
        for msg in conversation_history[-5:]:
            role = msg.get("role", "user").title()
            content = msg.get("content", "")
            context_lines.append(f"{role}: {content}")
        context_lines.append(f"User: {user_message}")
        context = "\n".join(context_lines)
        
        # Build system prompt
        boss_name = self.tenant.name or "Boss"
        system_prompt = f"""You are {boss_name}'s friendly AI assistant.

Your role is to handle greetings, small talk, and general queries that don't require specialized tools.

You can:
- Respond to greetings ("Hi", "Hello", "Thanks", etc.)
- Answer questions about your capabilities
- Engage in friendly conversation
- Provide general assistance

If you cannot handle the query or it requires specialized tools (calendar, meetings, emails), indicate that you need to escalate.

Respond naturally and helpfully. Keep responses brief and friendly."""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"Handle this query:\n\n{context}",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.7,
            )
            
            response_text = response.content.strip()
            
            # Check if response indicates escalation needed
            escalation_keywords = ["i'm not sure", "i can't", "i don't know", "i need", "escalate"]
            needs_escalation = any(kw in response_text.lower() for kw in escalation_keywords)
            
            if needs_escalation:
                return {
                    "status": "escalated",
                    "response": "I'm not sure how to help with that.",
                    "error": "Query requires specialized handling",
                }
            else:
                return {
                    "status": "handled",
                    "response": response_text,
                }
        
        except Exception as e:
            logger.error(f"Failed to handle query: {e}", exc_info=True)
            return {
                "status": "escalated",
                "response": "I'm not sure how to help with that.",
                "error": str(e),
            }




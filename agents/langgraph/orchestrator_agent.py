"""
Orchestrator Agent - Routes messages to appropriate specialized agents.

Uses LLM-based intent classification to determine which agent(s) should handle the request.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Dict, Any

from llm.factory import LLMProviderFactory
from .state import BossChatState, add_error_to_state
from .monitoring import track_agent_execution, log_intent_classification

logger = logging.getLogger(__name__)

VALID_NEXT_AGENTS = {
    "calendar_meeting_agent",
    "meeting_minutes_agent",
    "message_agent",
    "general_agent",
}


class OrchestratorAgent:
    """
    Orchestrator agent that classifies intent and routes to appropriate agents.
    
    Responsibilities:
    - Analyze user message
    - Classify intent using LLM
    - Determine which agent(s) should handle the request
    - Set next_agents in state
    """
    
    def __init__(self, tenant):
        """
        Initialize orchestrator agent.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
    
    def run(self, state: BossChatState) -> BossChatState:
        """
        Execute orchestrator agent.
        
        Args:
            state: Current state
        
        Returns:
            Updated state with intent and next_agents set
        """
        user_message = state.get("user_message", "")
        conversation_history = state.get("conversation_history", [])
        
        logger.info(f"Orchestrator analyzing message: {user_message[:100]}...")
        
        # Get metrics from state if available
        metrics = state.get("metadata", {}).get("metrics")
        
        try:
            # Track execution time
            if metrics:
                exec_context = track_agent_execution(metrics, "orchestrator_agent", state)
            else:
                # No-op context manager if metrics not available
                from contextlib import nullcontext
                exec_context = nullcontext()
            
            with exec_context:
                # Classify intent and determine routing
                result = self._classify_intent(user_message, conversation_history)
                
                # Check if fallback was used (low confidence indicates fallback)
                used_fallback = result.get("confidence", 1.0) < 0.8
                if used_fallback:
                    # Likely used fallback, add error for tracking
                    state = add_error_to_state(
                        state, 
                        "orchestrator_agent", 
                        "LLM classification failed, used keyword-based fallback", 
                        "classification_fallback"
                    )
                
                # Log intent classification
                if metrics:
                    log_intent_classification(
                        metrics,
                        user_message,
                        result["intent"],
                        result["next_agents"],
                        confidence=result.get("confidence"),
                        reasoning=result.get("reasoning"),
                        used_fallback=used_fallback,
                    )
                
                # Update state
                state["intent"] = result["intent"]
                state["next_agents"] = result["next_agents"]
                
                logger.info(
                    f"Orchestrator classified intent: {result['intent']}, "
                    f"routing to: {result['next_agents']}"
                )
            
            return state
        
        except Exception as e:
            logger.error(f"Orchestrator error: {e}", exc_info=True)
            if metrics:
                metrics.log_error("orchestrator_agent", "classification_error", str(e), {"exception": e})
            state = add_error_to_state(state, "orchestrator_agent", str(e), "classification_error")
            # Fallback: route to general_agent
            state["intent"] = "general"
            state["next_agents"] = ["general_agent"]
            return state
    
    def _classify_intent(
        self,
        user_message: str,
        conversation_history: list,
    ) -> Dict[str, Any]:
        """
        Classify user intent and determine which agent(s) to route to.
        
        Args:
            user_message: User's message
            conversation_history: Conversation history for context
        
        Returns:
            Dict with "intent" and "next_agents" keys
        """
        # Build context from conversation history
        context_lines = []
        for msg in conversation_history[-3:]:  # Last 3 for context (reduced to avoid over-influence)
            role = msg.get("role", "user").title()
            content = msg.get("content", "")
            context_lines.append(f"{role}: {content}")
        context_lines.append(f"User: {user_message}")
        context = "\n".join(context_lines)
        
        # Check for simple greetings/acknowledgments first (before context influences decision)
        msg_lower = user_message.lower().strip()
        # Match the whole (punctuation-stripped) message, not substrings:
        # "ok" is a substring of "book"/"look", so short commands like
        # "Book a meeting with Sarah" were misrouted as greetings.
        simple_greetings = {
            "okay", "ok", "thanks", "thank you", "thank", "alright", "sure",
            "got it", "understood", "ok thanks", "okay thanks", "ok thank you",
            "okay thank you", "thanks a lot", "thank you so much",
        }
        normalized = re.sub(r"[^\w\s]", "", msg_lower).strip()
        normalized = re.sub(r"\s+", " ", normalized)
        if normalized in simple_greetings:
            # Simple acknowledgment/greeting - route to general_agent regardless of context
            logger.info(f"Detected simple greeting/acknowledgment: '{user_message}', routing to general_agent")
            return {
                "intent": "greeting",
                "next_agents": ["general_agent"],
                "confidence": 0.9,
                "reasoning": "Simple greeting/acknowledgment detected",
            }
        
        # Build system prompt
        boss_name = self.tenant.name or "Boss"
        system_prompt = f"""You are an orchestrator for {boss_name}'s AI assistant.

Your job is to analyze the user's message and classify the intent, then determine which specialized agent(s) should handle the request.

Available agents:
1. calendar_meeting_agent - Handles calendar operations (list, book, update, delete events, check availability)
2. meeting_minutes_agent - Retrieves and extracts information from meeting transcripts
3. message_agent - Sends emails/messages (standalone requests only, not post-booking invitations)
4. general_agent - Handles greetings, small talk, and general queries

Intent categories:
- calendar_query: Questions about calendar, schedule, meetings, availability (e.g., "What meetings do I have today?", "Am I free tomorrow at 2pm?")
- book_meeting: Request to book/create a new meeting (e.g., "Book a meeting with Sarah tomorrow at 2pm")
- update_meeting: Request to update/modify an existing meeting (e.g., "Move Monday's meeting to Tuesday")
- delete_meeting: Request to delete/cancel a meeting (e.g., "Cancel tomorrow's 3pm meeting")
- meeting_transcript: Questions about meeting transcripts (e.g., "Show me the transcript from yesterday's standup", "What were the action items from this morning's meeting?")
- send_email: Standalone email request (e.g., "Send an email to john@example.com about the project")
- greeting: Greetings and acknowledgments (e.g., "Hi", "Thanks", "Thank you", "Okay", "Okay, thank you", "Got it", "Alright")
- general: General queries that don't fit other categories, or unclear intent

CRITICAL: Simple acknowledgments like "Okay", "Thank you", "Thanks", "Okay, thank you" should ALWAYS be classified as "greeting" and routed to general_agent, even if the previous conversation was about transcripts or meetings. Do NOT route acknowledgments to meeting_minutes_agent or other specialized agents.

Routing rules:
- calendar_query → calendar_meeting_agent
- book_meeting → calendar_meeting_agent (message_agent will be called automatically if booking succeeds)
- update_meeting → calendar_meeting_agent (message_agent will be called automatically if update succeeds)
- delete_meeting → calendar_meeting_agent (message_agent will be called automatically if delete succeeds)
- meeting_transcript → meeting_minutes_agent
- send_email → message_agent
- greeting → general_agent
- general → general_agent

If intent is unclear or confidence is low, route to general_agent.

Respond with ONLY a JSON object in this format:
{{
    "intent": "one of the intent categories above",
    "next_agents": ["agent_name"],
    "confidence": 0.0-1.0,
    "reasoning": "brief explanation"
}}"""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"Analyze this message and classify the intent:\n\n{context}",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.1,  # Low temperature for consistent classification
            )
            
            # Parse JSON response
            content = response.content.strip()
            
            # Remove markdown code blocks if present
            if content.startswith("```"):
                content = re.sub(r"```(?:json)?\n?", "", content).strip()
                content = re.sub(r"```\s*$", "", content).strip()
            
            result = json.loads(content)
            
            # Validate result
            intent = result.get("intent", "general")
            next_agents = result.get("next_agents", ["general_agent"])
            # Validate LLM output types: a bare string made the graph router
            # take next_agents[0] == "c" and silently fall through to the
            # responder; a string confidence made "< 0.5" raise TypeError.
            if isinstance(next_agents, str):
                next_agents = [next_agents]
            if not isinstance(next_agents, list):
                next_agents = []
            next_agents = [a for a in next_agents if a in VALID_NEXT_AGENTS] or ["general_agent"]
            try:
                confidence = float(result.get("confidence", 0.5))
            except (TypeError, ValueError):
                confidence = 0.5
            
            # If confidence is too low, route to general_agent
            if confidence < 0.5:
                logger.warning(f"Low confidence ({confidence}) in intent classification, routing to general_agent")
                intent = "general"
                next_agents = ["general_agent"]
            
            return {
                "intent": intent,
                "next_agents": next_agents,
                "confidence": confidence,
                "reasoning": result.get("reasoning", ""),
            }
        
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse orchestrator JSON response: {e}")
            # Fallback to keyword-based classification
            # Note: Error will be added by run() method when it catches this
            return self._fallback_classify_intent(user_message)
        except Exception as e:
            logger.error(f"Intent classification failed: {e}", exc_info=True)
            # Fallback to keyword-based classification
            # Note: Error will be added by run() method when it catches this
            return self._fallback_classify_intent(user_message)
    
    def _fallback_classify_intent(self, user_message: str) -> Dict[str, Any]:
        """
        Fallback keyword-based intent classification.
        
        Args:
            user_message: User's message
        
        Returns:
            Dict with "intent" and "next_agents"
        """
        msg_lower = user_message.lower()
        
        # Calendar-related keywords
        calendar_keywords = ["calendar", "meeting", "schedule", "appointment", "event", "availability", "free", "busy"]
        book_keywords = ["book", "schedule", "create", "add", "set up"]
        update_keywords = ["move", "reschedule", "change", "update", "modify"]
        delete_keywords = ["cancel", "delete", "remove", "call off"]
        
        # Meeting transcript keywords
        transcript_keywords = ["transcript", "minutes", "summary", "action items", "decisions", "what was discussed"]
        
        # Email keywords
        email_keywords = ["send email", "email to", "message to"]
        
        # Greeting keywords
        greeting_keywords = ["hi", "hello", "hey", "thanks", "thank you", "bye", "goodbye"]
        
        # Check for booking intent
        if any(kw in msg_lower for kw in book_keywords) and any(kw in msg_lower for kw in calendar_keywords):
            return {
                "intent": "book_meeting",
                "next_agents": ["calendar_meeting_agent"],
                "confidence": 0.7,
                "reasoning": "Keyword-based: booking request detected",
            }
        
        # Check for update intent
        if any(kw in msg_lower for kw in update_keywords) and any(kw in msg_lower for kw in calendar_keywords):
            return {
                "intent": "update_meeting",
                "next_agents": ["calendar_meeting_agent"],
                "confidence": 0.7,
                "reasoning": "Keyword-based: update request detected",
            }
        
        # Check for delete intent
        if any(kw in msg_lower for kw in delete_keywords) and any(kw in msg_lower for kw in calendar_keywords):
            return {
                "intent": "delete_meeting",
                "next_agents": ["calendar_meeting_agent"],
                "confidence": 0.7,
                "reasoning": "Keyword-based: delete request detected",
            }
        
        # Check for calendar query
        if any(kw in msg_lower for kw in calendar_keywords):
            return {
                "intent": "calendar_query",
                "next_agents": ["calendar_meeting_agent"],
                "confidence": 0.7,
                "reasoning": "Keyword-based: calendar query detected",
            }
        
        # Check for transcript intent
        if any(kw in msg_lower for kw in transcript_keywords):
            return {
                "intent": "meeting_transcript",
                "next_agents": ["meeting_minutes_agent"],
                "confidence": 0.7,
                "reasoning": "Keyword-based: transcript request detected",
            }
        
        # Check for email intent
        if any(kw in msg_lower for kw in email_keywords):
            return {
                "intent": "send_email",
                "next_agents": ["message_agent"],
                "confidence": 0.7,
                "reasoning": "Keyword-based: email request detected",
            }
        
        # Check for greeting
        if any(kw in msg_lower for kw in greeting_keywords):
            return {
                "intent": "greeting",
                "next_agents": ["general_agent"],
                "confidence": 0.7,
                "reasoning": "Keyword-based: greeting detected",
            }
        
        # Default to general
        return {
            "intent": "general",
            "next_agents": ["general_agent"],
            "confidence": 0.5,
            "reasoning": "Keyword-based: no specific intent detected, defaulting to general",
        }




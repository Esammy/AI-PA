"""
Responder Agent - Synthesizes outputs and responds to user.

This is the ONLY agent that generates responses to users.
All other agents work internally and update state.
"""
from __future__ import annotations

import logging
from typing import Dict, Any

from llm.factory import LLMProviderFactory
from .state import BossChatState, add_error_to_state
from .monitoring import track_agent_execution

logger = logging.getLogger(__name__)


class ResponderAgent:
    """
    Responder Agent - Final response synthesis.
    
    Responsibilities:
    - Aggregate all agent outputs
    - Synthesize natural language response
    - Handle multiple errors gracefully
    - Generate final response for user
    """
    
    def __init__(self, tenant):
        """
        Initialize responder agent.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
    
    def run(self, state: BossChatState) -> BossChatState:
        """
        Execute responder agent.
        
        Args:
            state: Current state with all agent outputs
        
        Returns:
            Updated state with final_response
        """
        user_message = state.get("user_message", "")
        agent_outputs = state.get("agent_outputs", {})
        errors = state.get("errors", [])
        conversation_history = state.get("conversation_history", [])
        
        logger.info("Responder agent synthesizing response")
        
        # Get metrics from state if available
        metrics = state.get("metadata", {}).get("metrics")
        
        try:
            # Track execution time
            if metrics:
                exec_context = track_agent_execution(metrics, "responder_agent", state)
            else:
                from contextlib import nullcontext
                exec_context = nullcontext()
            
            with exec_context:
                # Synthesize response
                response = self._synthesize_response(
                    user_message,
                    agent_outputs,
                    errors,
                    conversation_history,
                )
                
                # Ensure response is always a non-empty string
                if not response or not isinstance(response, str):
                    logger.warning(f"Responder got invalid response: {response}, type: {type(response)}")
                    response = "I encountered an error generating a response. Please try again."
                else:
                    response = response.strip()
                    if not response:
                        logger.warning("Responder got empty response after stripping")
                        response = "I processed your request but didn't generate a response. Please try again."
                
                # Update state - ensure it's always a string
                state["final_response"] = str(response)
                
                logger.info(f"Responder agent completed with response length: {len(response)}, first 100 chars: {response[:100]}")
            
            return state
        
        except Exception as e:
            logger.error(f"Responder agent error: {e}", exc_info=True)
            if metrics:
                metrics.log_error("responder_agent", "synthesis_error", str(e), {"exception": e})
            state = add_error_to_state(state, "responder_agent", str(e), "synthesis_error")
            state["final_response"] = "I encountered an error generating a response. Please try again."
            return state
    
    def _synthesize_response(
        self,
        user_message: str,
        agent_outputs: Dict[str, Any],
        errors: list,
        conversation_history: list,
    ) -> str:
        """
        Synthesize natural language response from agent outputs.
        
        Args:
            user_message: Original user message
            agent_outputs: Outputs from all agents
            errors: List of errors encountered
            conversation_history: Conversation history
        
        Returns:
            Natural language response
        """
        # Check if meeting_minutes_agent has a response - use it directly
        minutes_output = agent_outputs.get("meeting_minutes", {})
        if minutes_output:
            status = minutes_output.get("status", "")
            if status == "success":
                response = minutes_output.get("response", "")
                if response and response.strip():
                    # Meeting minutes agent has already processed and generated a response
                    # Use it directly without further interpretation
                    logger.info(f"Using meeting_minutes_agent response directly: {len(response)} chars")
                    return response.strip()
            elif status == "skipped":
                # Meeting minutes agent was called but shouldn't have been
                # Let the responder synthesize a response normally
                logger.info("Meeting minutes agent skipped - no transcript request detected")
                # Continue to normal synthesis below
        
        # Build context summary
        context_summary = self._build_context_summary(agent_outputs, errors)
        
        # Build conversation context
        context_lines = []
        for msg in conversation_history[-5:]:
            role = msg.get("role", "user").title()
            content = msg.get("content", "")
            context_lines.append(f"{role}: {content}")
        context_lines.append(f"User: {user_message}")
        conversation_context = "\n".join(context_lines)
        
        # Build system prompt
        boss_name = self.tenant.name or "Boss"
        system_prompt = f"""You are {boss_name}'s AI assistant responding to a user query.

Your job is to synthesize a natural, helpful response based on the agent outputs and any errors that occurred.

Guidelines:
- Be clear and concise
- Use the responses from specialized agents directly when available (meeting_minutes_agent, general_agent)
- If a meeting transcript response is provided, use it as-is - the meeting_minutes_agent has already processed it
- If a general response is provided, use it as-is
- Acknowledge what was accomplished
- If there were errors, mention them gracefully
- If multiple things happened, summarize them naturally
- Don't mention internal agent names or technical details
- Be professional but friendly

Example responses:
- If booking succeeded: "I've booked the meeting with Sarah for tomorrow at 2pm and sent her an invitation."
- If booking failed: "I couldn't book that time slot - it's already occupied. Would you like me to suggest alternative times?"
- If meeting transcript response provided: Use the response from meeting_minutes_agent directly
- If general query handled: Use the response from general_agent
- If multiple errors: "I found your meetings but couldn't send the email and couldn't access the transcript. Would you like me to retry?"

Generate a natural response based on the context below."""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"""User asked: {user_message}

Conversation context:
{conversation_context}

Agent results:
{context_summary}

Synthesize a clear, natural response. If a specialized agent (meeting_minutes_agent, general_agent) has already provided a response, use it directly.""",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.3,  # Lower temperature for more literal responses
            )
            
            return response.content.strip()
        
        except Exception as e:
            logger.error(f"Failed to synthesize response: {e}", exc_info=True)
            # Fallback response
            return self._generate_fallback_response(agent_outputs, errors)
    
    def _build_context_summary(
        self,
        agent_outputs: Dict[str, Any],
        errors: list,
    ) -> str:
        """
        Build a summary of agent outputs and errors for LLM context.
        
        Args:
            agent_outputs: Outputs from all agents
            errors: List of errors
        
        Returns:
            Formatted context summary string
        """
        summary_lines = []
        
        # Calendar meeting results
        calendar_output = agent_outputs.get("calendar_meeting", {})
        if calendar_output:
            action = calendar_output.get("action", "")
            status = calendar_output.get("status", "")
            if status == "success":
                if action == "list":
                    count = calendar_output.get("count", 0)
                    events = calendar_output.get("events", [])
                    summary_lines.append(f"✅ Found {count} calendar event(s)")
                    
                    # Include actual event details
                    if events:
                        summary_lines.append("\nEvent details:")
                        for i, event in enumerate(events[:10], 1):  # Limit to 10 events
                            title = event.get("title", "Untitled")
                            start_time = event.get("start_time", "TBD")
                            end_time = event.get("end_time", "")
                            description = event.get("description", "")
                            attendees = event.get("attendees", [])
                            
                            event_line = f"{i}. {title}"
                            if start_time != "TBD":
                                if end_time:
                                    event_line += f" - {start_time} to {end_time}"
                                else:
                                    event_line += f" - {start_time}"
                            if description:
                                event_line += f"\n   Description: {description}"
                            if attendees:
                                attendee_emails = ", ".join(attendees[:3])  # Limit to 3 attendees
                                if len(attendees) > 3:
                                    attendee_emails += f" and {len(attendees) - 3} more"
                                event_line += f"\n   Attendees: {attendee_emails}"
                            summary_lines.append(event_line)
                elif action == "book_event":
                    summary_lines.append("✅ Successfully booked meeting")
                elif action == "update":
                    summary_lines.append("✅ Successfully updated meeting")
                elif action == "delete":
                    summary_lines.append("✅ Successfully deleted meeting")
            else:
                error = calendar_output.get("error", "Unknown error")
                summary_lines.append(f"❌ Calendar operation failed: {error}")
        
        # Meeting minutes results
        minutes_output = agent_outputs.get("meeting_minutes", {})
        if minutes_output:
            status = minutes_output.get("status", "")
            if status == "success":
                response = minutes_output.get("response", "")
                if response:
                    # Meeting minutes agent has already generated a response
                    summary_lines.append(f"✅ Meeting transcript processed: {response[:200]}...")
                else:
                    summary_lines.append("✅ Retrieved meeting transcript")
            else:
                error = minutes_output.get("error", "Unknown error")
                summary_lines.append(f"❌ Failed to retrieve transcript: {error}")
        
        # Message results
        message_output = agent_outputs.get("message", {})
        if message_output:
            status = message_output.get("status", "")
            if status == "sent":
                summary_lines.append("✅ Email/message sent successfully")
            elif status == "partial":
                # Some recipients got it: don't report this as a total failure.
                failed = message_output.get("failed_emails") or []
                summary_lines.append(
                    f"⚠️ {message_output.get('message', 'Email sent to some recipients')}"
                    + (f" (failed: {', '.join(failed)})" if failed else "")
                )
            elif status == "skipped":
                # message_agent puts the explanation in "message", not "reason".
                reason = message_output.get("reason") or message_output.get("message", "")
                summary_lines.append(f"⏭️ Email skipped: {reason}")
            else:
                error = message_output.get("error", "Unknown error")
                summary_lines.append(f"❌ Failed to send email: {error}")
        
        # General agent results
        general_output = agent_outputs.get("general", {})
        if general_output:
            status = general_output.get("status", "")
            if status == "handled":
                response = general_output.get("response", "")
                summary_lines.append(f"✅ General response: {response}")
            else:
                summary_lines.append("⚠️ General agent escalated (couldn't handle)")
        
        # Errors
        if errors:
            error_summary = ", ".join([e.get("error", "Unknown") for e in errors[:3]])
            summary_lines.append(f"⚠️ Errors encountered: {error_summary}")
        
        return "\n".join(summary_lines) if summary_lines else "No agent outputs available"
    
    def _generate_fallback_response(
        self,
        agent_outputs: Dict[str, Any],
        errors: list,
    ) -> str:
        """
        Generate a fallback response if LLM synthesis fails.
        
        Args:
            agent_outputs: Outputs from all agents
            errors: List of errors
        
        Returns:
            Fallback response string
        """
        # Check for meeting_minutes_agent response
        minutes_output = agent_outputs.get("meeting_minutes", {})
        if minutes_output.get("status") == "success":
            response = minutes_output.get("response", "")
            if response and response.strip():
                return response
        
        # Check for general_agent response
        general_output = agent_outputs.get("general", {})
        if general_output.get("status") == "handled":
            response = general_output.get("response", "")
            if response:
                return response
        
        # Check for successful operations
        calendar_output = agent_outputs.get("calendar_meeting", {})
        if calendar_output.get("status") == "success":
            action = calendar_output.get("action", "")
            if action == "book_event":
                return "I've successfully booked the meeting for you."
            elif action == "list":
                count = calendar_output.get("count", 0)
                return f"I found {count} events in your calendar."
        
        # Check for errors
        if errors:
            return "I encountered some errors processing your request. Please try again."
        
        # Default fallback
        return "I've processed your request. Is there anything else I can help with?"




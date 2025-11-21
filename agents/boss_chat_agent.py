"""
Boss Chat Agent - Handles conversations for the executive managing their schedule.

This agent has full tool access (boss level) and focuses on:
- Querying calendar (list meetings, check availability)
- Getting meeting details
- Managing schedule
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from django.utils import timezone

from llm.factory import LLMProviderFactory
from tenancy.models import Conversation
from tools import CalendarTool, EmailTool, WhatsAppTool

from .base_agent import BaseAgent

logger = logging.getLogger(__name__)


class BossChatAgent(BaseAgent):
    """
    Boss Chat Agent for executive interactions.
    
    Handles conversations with the boss managing their schedule.
    Has access to full tools (boss access level).
    
    Available tools:
    - CalendarTool (boss): All operations including list, update, delete
    - EmailTool (boss): Send custom emails, read emails
    - WhatsAppTool (boss): Send WhatsApp messages
    """
    
    def __init__(self, tenant, conversation_id: str | None = None, **kwargs):
        """
        Initialize Boss Chat Agent.
        
        Args:
            tenant: Tenant instance
            conversation_id: Optional existing conversation ID to continue
            **kwargs: Additional configuration
        """
        super().__init__(tenant, **kwargs)
        self.conversation_id = conversation_id
        self.conversation: Conversation | None = None
        
        # Initialize tools with boss access
        self.tools = {
            "calendar": CalendarTool(tenant=tenant, access_level="boss"),
            "email": EmailTool(tenant=tenant, access_level="boss"),
            "whatsapp": WhatsAppTool(tenant=tenant, access_level="boss"),
        }
        
        self._load_conversation()
    
    def _load_conversation(self):
        """Load or create conversation."""
        if self.conversation_id:
            try:
                self.conversation = Conversation.objects.for_tenant(self.tenant).get(
                    id=self.conversation_id
                )
            except Conversation.DoesNotExist:
                self.conversation = None
    
    def execute(self, input_data: Dict[str, Any], context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        Process a chat message and generate response.
        
        Args:
            input_data: {
                "message": "Boss's message text",
            }
            context: Optional context from previous messages
        
        Returns:
            {
                "success": bool,
                "response": "Agent's text response",
                "conversation_id": "uuid",
            }
        """
        user_message = input_data.get("message", "")
        if not user_message:
            return {
                "success": False,
                "error": "Message is required",
            }
        
        # Get or create conversation
        if not self.conversation:
            self.conversation = Conversation.objects.create(
                tenant=self.tenant,
                channel=Conversation.CHANNEL_CHAT,
                subject="Boss Chat Conversation",
                transcript=f"User: {user_message}",
                agent_role="boss_assistant",
            )
            self.conversation_id = str(self.conversation.id)
        
        # Get conversation history
        conversation_history = self._get_conversation_history()
        
        # Generate response using LLM
        try:
            # Check if this is a calendar query that needs tool calling
            response = self._handle_message_with_tools(user_message, conversation_history, input_data)
            
            # Update conversation transcript
            self._update_transcript(user_message, response["response"])
            
            return {
                "success": True,
                "response": response["response"],
                "conversation_id": self.conversation_id,
                "tool_results": response.get("tool_results", {}),
            }
        
        except Exception as e:
            logger.error(f"Boss chat agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "conversation_id": self.conversation_id,
                "response": "I encountered an error processing your request. Please try again.",
            }
    
    def _get_conversation_history(self) -> list[Dict[str, str]]:
        """Get conversation history for context."""
        if not self.conversation:
            return []
        
        # Use structured messages if available
        if self.conversation.messages:
            return [
                {"role": msg.get("role", "user"), "content": msg.get("content", "")}
                for msg in self.conversation.messages
                if msg.get("content")
            ]
        
        # Fallback: parse legacy transcript field
        if not self.conversation.transcript:
            return []
        
        messages = []
        transcript = self.conversation.transcript.strip()
        parts = transcript.split('\n\n')
        
        for part in parts:
            part = part.strip()
            if not part:
                continue
            
            if part.startswith('User:'):
                content = part.replace('User:', '').strip()
                if content:
                    messages.append({"role": "user", "content": content})
            elif part.startswith('Assistant:'):
                content = part.replace('Assistant:', '').strip()
                if content:
                    messages.append({"role": "assistant", "content": content})
        
        return messages
    
    def _build_system_prompt(self) -> str:
        """Build system prompt for boss assistant."""
        boss_name = self.tenant.name or "Boss"
        
        # Get agent configuration
        try:
            from tenancy.models import AgentConfig
            config = AgentConfig.objects.for_tenant(self.tenant).first()
        except Exception:
            config = None
        
        # Build persona description
        if config and config.persona_name:
            persona_intro = f"You are {config.persona_name}, an AI personal assistant working for {boss_name}."
            if config.persona_description:
                persona_intro += f" {config.persona_description}"
        else:
            persona_intro = f"You are a friendly AI personal assistant working for {boss_name}."
        
        # Build tone and style instructions
        tone_instruction = ""
        if config:
            tone = config.tone or "professional"
            language_style = config.language_style or "clear"
            tone_instruction = f"\nCommunication Style:\n- Tone: {tone}\n- Language Style: {language_style}"
            
            if config.response_style:
                style_parts = []
                if config.response_style.get("use_emojis"):
                    style_parts.append("You may use emojis sparingly when appropriate")
                if config.response_style.get("formality_level"):
                    style_parts.append(f"Formality level: {config.response_style.get('formality_level')}")
                if style_parts:
                    tone_instruction += "\n- " + "\n- ".join(style_parts)
        
        # Custom instructions
        custom_instructions = ""
        if config and config.custom_instructions:
            custom_instructions = f"\n\nAdditional Instructions:\n{config.custom_instructions}"
        
        system_prompt = f"""{persona_intro}

You are speaking directly with {boss_name} - your boss/executive.

Your role is to help {boss_name} manage their schedule and stay organized. You can:
1. Check their calendar and availability
2. Provide summaries of upcoming meetings
3. Answer questions about their schedule ("How many meetings do I have today?", "What's on my calendar tomorrow?")
4. Help them find free time slots
5. Provide meeting details and context

CRITICAL - NEVER HALLUCINATE:
- You are speaking TO {boss_name}, not about them
- Use "you/your" when referring to {boss_name}'s schedule
- {boss_name} is NOT booking meetings with themselves
- Focus on information retrieval and schedule management
- Be direct and efficient - {boss_name} is busy

**EXTREMELY IMPORTANT - YOU MUST USE TOOLS:**
- You MUST use the calendar tool to check meetings and availability
- NEVER make up information about meetings or schedule
- If asked about meetings, use: calendar.list_today(), calendar.list_tomorrow(), or calendar.list_week()
- If asked about availability, use: calendar.check_availability()
- ALWAYS verify information with tools before stating it as fact

Available tools:
- calendar.list_today() - List today's meetings
- calendar.list_tomorrow() - List tomorrow's meetings
- calendar.list_week() - List this week's meetings
- calendar.check_availability(preferred_times, duration_minutes) - Check if time slots are free
- calendar.get_event_details(event_id) - Get details of a specific meeting

Correct workflow:
1. User asks: "How many meetings do I have today?"
2. You call: calendar.list_today()
3. You get results: {{"events": [...]}}
4. You respond: "You have X meetings today: ..."

WRONG workflow (NEVER DO THIS):
1. User asks: "How many meetings do I have today?"
2. You respond: "You have 2 meetings today" ❌ (without calling tool){tone_instruction}

Keep responses concise and actionable. ALWAYS use tools to get real data.{custom_instructions}
"""
        return system_prompt
    
    def _handle_message_with_tools(
        self,
        user_message: str,
        conversation_history: list[Dict[str, str]],
        input_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Handle message with tool calling capability.
        
        Detects if message requires tool usage and calls appropriate tools.
        """
        message_lower = user_message.lower()
        tool_results = {}
        
        # Detect calendar queries
        calendar_keywords = [
            "meeting", "schedule", "calendar", "free", "available", 
            "busy", "appointment", "today", "tomorrow", "week", "next"
        ]
        is_calendar_query = any(keyword in message_lower for keyword in calendar_keywords)
        
        if is_calendar_query:
            # Determine which calendar operation to perform
            # Note: We don't check calendar connection here - let the tool handle that
            # This ensures consistent error messages and proper tool execution
            if any(phrase in message_lower for phrase in ["today", "today's"]):
                logger.info("Calling calendar.list_today()")
                try:
                    result = self.tools["calendar"].list_today()
                    tool_results["calendar_list_today"] = result
                    
                    # Check for errors
                    if not result.get("success"):
                        error_msg = result.get("error", "Unknown error")
                        error_message = result.get("message", "")
                        
                        if error_msg == "calendar_not_connected":
                            response_text = "I'd love to check your calendar, but it looks like Google Calendar isn't connected yet. Please connect your calendar first."
                        elif error_message:
                            response_text = f"I encountered an error checking your calendar: {error_message}"
                        else:
                            response_text = f"I encountered an error checking your calendar: {error_msg}"
                        
                        return {
                            "response": response_text,
                            "tool_results": tool_results
                        }
                    
                    # Generate response based on results
                    if result.get("events"):
                        events = result["events"]
                        response_text = f"You have {len(events)} meeting(s) today:\n\n"
                        for event in events:
                            response_text += f"- {event.get('title', 'Untitled')} at {event.get('start_time', 'Unknown time')}\n"
                    else:
                        response_text = "You have no meetings scheduled for today. Your calendar is clear! 📅"
                    
                    return {
                        "response": response_text,
                        "tool_results": tool_results
                    }
                except Exception as e:
                    logger.error(f"Error calling calendar.list_today(): {e}", exc_info=True)
                    return {
                        "response": f"I encountered an error checking your calendar: {str(e)}",
                        "tool_results": {"error": str(e)}
                    }
            
            elif any(phrase in message_lower for phrase in ["tomorrow", "tomorrow's"]):
                logger.info("Calling calendar.list_tomorrow()")
                try:
                    result = self.tools["calendar"].list_tomorrow()
                    tool_results["calendar_list_tomorrow"] = result
                    
                    # Check for errors
                    if not result.get("success"):
                        error_msg = result.get("error", "Unknown error")
                        error_message = result.get("message", "")
                        
                        if error_msg == "calendar_not_connected":
                            response_text = "I'd love to check your calendar, but it looks like Google Calendar isn't connected yet. Please connect your calendar first."
                        elif error_message:
                            response_text = f"I encountered an error checking your calendar: {error_message}"
                        else:
                            response_text = f"I encountered an error checking your calendar: {error_msg}"
                        
                        return {
                            "response": response_text,
                            "tool_results": tool_results
                        }
                    
                    # Generate response based on results
                    if result.get("events"):
                        events = result["events"]
                        response_text = f"You have {len(events)} meeting(s) tomorrow:\n\n"
                        for event in events:
                            response_text += f"- {event.get('title', 'Untitled')} at {event.get('start_time', 'Unknown time')}\n"
                    else:
                        response_text = "You have no meetings scheduled for tomorrow. Your calendar is clear! 📅"
                    
                    return {
                        "response": response_text,
                        "tool_results": tool_results
                    }
                except Exception as e:
                    logger.error(f"Error calling calendar.list_tomorrow(): {e}", exc_info=True)
                    return {
                        "response": f"I encountered an error checking your calendar: {str(e)}",
                        "tool_results": {"error": str(e)}
                    }
            
            elif any(phrase in message_lower for phrase in ["week", "this week"]):
                logger.info("Calling calendar.list_week()")
                try:
                    result = self.tools["calendar"].list_week()
                    tool_results["calendar_list_week"] = result
                    
                    # Check for errors
                    if not result.get("success"):
                        error_msg = result.get("error", "Unknown error")
                        error_message = result.get("message", "")
                        
                        if error_msg == "calendar_not_connected":
                            response_text = "I'd love to check your calendar, but it looks like Google Calendar isn't connected yet. Please connect your calendar first."
                        elif error_message:
                            response_text = f"I encountered an error checking your calendar: {error_message}"
                        else:
                            response_text = f"I encountered an error checking your calendar: {error_msg}"
                        
                        return {
                            "response": response_text,
                            "tool_results": tool_results
                        }
                    
                    # Generate response based on results
                    if result.get("events"):
                        events = result["events"]
                        response_text = f"You have {len(events)} meeting(s) this week:\n\n"
                        for event in events[:10]:  # Limit to first 10
                            response_text += f"- {event.get('title', 'Untitled')} at {event.get('start_time', 'Unknown time')}\n"
                        if len(events) > 10:
                            response_text += f"\n...and {len(events) - 10} more"
                    else:
                        response_text = "You have no meetings scheduled for this week. Your calendar is clear! 📅"
                    
                    return {
                        "response": response_text,
                        "tool_results": tool_results
                    }
                except Exception as e:
                    logger.error(f"Error calling calendar.list_week(): {e}", exc_info=True)
                    return {
                        "response": f"I encountered an error checking your calendar: {str(e)}",
                        "tool_results": {"error": str(e)}
                    }
            
            elif any(phrase in message_lower for phrase in ["free", "available"]):
                # Availability check - need to extract time from message
                response_text = "I can check your availability! Could you specify a date and time? For example: 'Am I free tomorrow at 2pm?'"
                
                return {
                    "response": response_text,
                    "tool_results": tool_results
                }
            
            else:
                # General calendar query - default to listing today's meetings
                # This handles queries like "rest of the day", "any meetings", etc.
                logger.info("General calendar query detected, calling calendar.list_today() as default")
                try:
                    result = self.tools["calendar"].list_today()
                    tool_results["calendar_list_today"] = result
                    
                    # Check for errors
                    if not result.get("success"):
                        error_msg = result.get("error", "Unknown error")
                        error_message = result.get("message", "")
                        
                        if error_msg == "calendar_not_connected":
                            response_text = "I'd love to check your calendar, but it looks like Google Calendar isn't connected yet. Please connect your calendar first."
                        elif error_message:
                            response_text = f"I encountered an error checking your calendar: {error_message}"
                        else:
                            response_text = f"I encountered an error checking your calendar: {error_msg}"
                        
                        return {
                            "response": response_text,
                            "tool_results": tool_results
                        }
                    
                    # Generate response based on results
                    if result.get("events"):
                        events = result["events"]
                        response_text = f"You have {len(events)} meeting(s) for the rest of today:\n\n"
                        for event in events:
                            response_text += f"- {event.get('title', 'Untitled')} at {event.get('start_time', 'Unknown time')}\n"
                    else:
                        response_text = "You have no meetings scheduled for the rest of today. Your calendar is clear! 📅"
                    
                    return {
                        "response": response_text,
                        "tool_results": tool_results
                    }
                except Exception as e:
                    logger.error(f"Error calling calendar.list_today(): {e}", exc_info=True)
                    return {
                        "response": f"I encountered an error checking your calendar: {str(e)}",
                        "tool_results": {"error": str(e)}
                    }
        
        # If not a calendar query, generate regular LLM response
        return self._generate_response(user_message, conversation_history, input_data)
    
    def _generate_response(
        self,
        user_message: str,
        conversation_history: list[Dict[str, str]],
        input_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Generate LLM response for the conversation."""
        system_prompt = self._build_system_prompt()
        
        # Build conversation context
        messages_for_llm = []
        
        # Add conversation history (last 10 messages)
        if conversation_history:
            for msg in conversation_history[-10:]:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if content.strip():
                    messages_for_llm.append(f"{role.title()}: {content}")
        
        # Add current user message
        messages_for_llm.append(f"User: {user_message}")
        messages_for_llm.append("Assistant:")
        
        # Build full prompt
        conversation_context = "\n".join(messages_for_llm)
        
        full_prompt = f"""{conversation_context}

Remember: Use tools to get real data. Never make up information about meetings or schedule."""
        
        # Get LLM response
        llm_response = LLMProviderFactory.generate_with_tracking(
            prompt=full_prompt,
            tenant=self.tenant,
            system_prompt=system_prompt,
            temperature=0.7,
        )
        
        return {
            "response": llm_response.content,
        }
    
    def _update_transcript(self, user_message: str, assistant_response: str):
        """Update conversation with structured messages."""
        if not self.conversation:
            return
        
        current_messages = self.conversation.messages or []
        
        # Add user message
        current_messages.append({
            "role": "user",
            "content": user_message,
            "timestamp": timezone.now().isoformat(),
        })
        
        # Add assistant response
        current_messages.append({
            "role": "assistant",
            "content": assistant_response,
            "timestamp": timezone.now().isoformat(),
        })
        
        self.conversation.messages = current_messages
        
        # Also update legacy transcript field
        current_transcript = self.conversation.transcript or ""
        new_transcript = f"{current_transcript}\n\nUser: {user_message}\nAssistant: {assistant_response}"
        self.conversation.transcript = new_transcript
        
        self.conversation.save(update_fields=['messages', 'transcript'])

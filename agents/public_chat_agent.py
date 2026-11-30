"""
Public Chat Agent - Simple LangChain agent with tool binding.

Uses LangChain agent with .bind() for flexible tool usage.
All utilities are in public_chat_util.py for easy debugging.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage
from langchain_core.tools import tool

from llm.factory import LLMProviderFactory
from tenancy.models import Conversation
from tools.calendar_tool import CalendarTool
from tools.email_tool import EmailTool
from core.input_validation import validate_message, InputValidationError

from .base_agent import BaseAgent
from .public_chat_util import (
    safe_validate_email,
    safe_validate_name,
    get_conversation_history,
    load_conversation,
    create_conversation,
    update_conversation,
    is_calendar_connected,
    generate_common_slots,
    is_availability_query,
    get_welcome_message,
    send_confirmation_email_async,
    DEFAULT_MEETING_DURATION,
    HISTORY_LIMIT,
    EMAIL_POOL_WORKERS,
)

logger = logging.getLogger(__name__)


class PublicChatAgent(BaseAgent):
    """
    Simple LangChain-based Public Chat Agent for meeting bookings.
    
    Uses LangChain agent with .bind() for flexible tool usage.
    All complex logic is in public_chat_util.py for easy debugging.
    """

    def __init__(self, tenant, conversation_id: Optional[str] = None, **kwargs):
        super().__init__(tenant, **kwargs)
        self.conversation_id = conversation_id
        self.conversation: Optional[Conversation] = None
        
        # Initialize tools
        self.calendar_tool = CalendarTool(tenant=tenant, access_level="public")
        self.email_tool = EmailTool(tenant=tenant, access_level="public")
        
        # Email executor for async operations
        self._email_executor = ThreadPoolExecutor(max_workers=EMAIL_POOL_WORKERS)
        
        # Load conversation
        self._load_conversation()
        
        # Create LangChain tools
        self.langchain_tools = self._create_langchain_tools()

    def _load_conversation(self) -> None:
        """Load existing conversation if ID provided."""
        self.conversation = load_conversation(self.tenant, self.conversation_id)

    def _create_langchain_tools(self) -> List:
        """Create LangChain tools from our tool instances."""
        
        @tool
        def check_availability(preferred_times: List[str], duration_minutes: int = DEFAULT_MEETING_DURATION) -> Dict[str, Any]:
            """
            Check calendar availability for given time slots.
            
            Args:
                preferred_times: List of time expressions like ["3pm", "tomorrow 2pm", "Monday 10am"]
                duration_minutes: Meeting duration in minutes (default: 30)
            
            Returns:
                Dict with success, available_slots, and error if any
            """
            if not is_calendar_connected(self.tenant):
                return {"success": False, "error": "Calendar not connected"}
            
            try:
                return self.calendar_tool.check_availability(
                    preferred_times=preferred_times,
                    duration_minutes=duration_minutes,
                )
            except Exception as e:
                logger.error(f"Availability check failed: {e}", exc_info=True)
                return {"success": False, "error": str(e)}
        
        @tool
        def book_meeting(
            contact_name: str,
            contact_email: str,
            meeting_purpose: str,
            preferred_times: List[str],
            duration_minutes: int = DEFAULT_MEETING_DURATION
        ) -> Dict[str, Any]:
            """
            Book a meeting in the calendar.
            
            Args:
                contact_name: Full name of the person booking
                contact_email: Email address of the person booking
                meeting_purpose: Purpose/description of the meeting
                preferred_times: List of preferred time expressions
                duration_minutes: Meeting duration in minutes (default: 30)
            
            Returns:
                Dict with success, meeting_details, and error if any
            """
            if not is_calendar_connected(self.tenant):
                return {"success": False, "error": "Calendar not connected"}

            # Tool arguments come from the LLM, which an anonymous visitor can
            # steer: validate them before inviting/emailing anyone.
            contact_email = safe_validate_email(contact_email)
            contact_name = safe_validate_name(contact_name)
            if not contact_email or not contact_name:
                return {"success": False, "error": "A valid name and email address are required"}
            try:
                duration_minutes = int(duration_minutes)
            except (TypeError, ValueError):
                duration_minutes = DEFAULT_MEETING_DURATION
            if not 15 <= duration_minutes <= 120:
                return {"success": False, "error": "Meeting duration must be between 15 and 120 minutes"}
            meeting_purpose = str(meeting_purpose or '')[:1000]
            preferred_times = [str(t)[:100] for t in (preferred_times or [])][:5]

            try:
                result = self.calendar_tool.book_event(
                    contact_name=contact_name,
                    contact_email=contact_email,
                    meeting_purpose=meeting_purpose,
                    preferred_times=preferred_times,
                    duration_minutes=duration_minutes,
                )
                
                # Send confirmation email if booking succeeded
                if result.get("success") and result.get("meeting_details"):
                    meeting_details = result.get("meeting_details", {})
                    if meeting_details.get("event_id"):
                        send_confirmation_email_async(
                            self.email_tool,
                            self._email_executor,
                            contact_email,
                            contact_name,
                            meeting_details,
                            result,
                        )
                
                return result
            except Exception as e:
                logger.error(f"Booking failed: {e}", exc_info=True)
                return {"success": False, "error": str(e)}
        
        return [check_availability, book_meeting]

    def execute(
        self, 
        input_data: Dict[str, Any], 
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Main entry point for processing user messages.
        
        Args:
            input_data: {
                "message": str,
                "contact_email": str (optional),
                "contact_name": str (optional)
            }
        
        Returns:
            Dict with success, response, conversation_id, etc.
        """
        # Validate input
        try:
            user_message = validate_message(input_data.get("message", ""))
        except InputValidationError as e:
            return {"success": False, "error": str(e)}

        # Optional contact fields (from form submission, etc.)
        contact_email = safe_validate_email(input_data.get("contact_email", ""))
        contact_name = safe_validate_name(input_data.get("contact_name", ""))

        # Create conversation if needed
        is_new_conversation = False
        if not self.conversation:
            is_new_conversation = True
            self.conversation = create_conversation(self.tenant, user_message)
            self.conversation_id = str(self.conversation.id)

        try:
            # Get conversation history
            history = get_conversation_history(self.conversation)
            
            # If this is a new conversation, return welcome message first
            if is_new_conversation and not history:
                welcome_message = get_welcome_message(self.tenant.name)
                
                # Store welcome message in conversation
                update_conversation(self.conversation, "", welcome_message)
                
                return {
                    "success": True,
                    "response": welcome_message,
                    "conversation_id": self.conversation_id,
                    "needs_more_info": True,
                    "structured_data": {},
                    "agent_results": {},
                    "is_welcome": True,
                }
            
            # Process message with LangChain agent
            response = self._process_with_langchain(
                user_message=user_message,
                conversation_history=history,
                contact_email=contact_email,
                contact_name=contact_name,
            )
            
            # Update conversation
            update_conversation(self.conversation, user_message, response)
            
            return {
                "success": True,
                "response": response,
                "conversation_id": self.conversation_id,
                "needs_more_info": True,  # LangChain agent handles this dynamically
                "structured_data": {},
                "agent_results": {},
            }
        
        except Exception as e:
            logger.error(f"Public chat agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "conversation_id": self.conversation_id,
                "response": "I encountered an error. Please try again or contact us directly.",
            }

    def _process_with_langchain(
        self,
        user_message: str,
        conversation_history: List[Dict[str, str]],
        contact_email: str,
        contact_name: str,
    ) -> str:
        """
        Process user message using LangChain agent with tool binding.
        
        This is the core method that uses LangChain's .bind() for flexible tool usage.
        """
        # Get LLM provider
        provider = LLMProviderFactory.get_provider_with_fallback()
        if not provider or not provider.client:
            logger.error("No LLM provider available")
            return "I'm having trouble connecting to my AI service. Please try again later."
        
        # Build conversation context
        messages = []
        
        # Add system prompt
        system_prompt = self._build_system_prompt(contact_email, contact_name)
        messages.append(SystemMessage(content=system_prompt))
        
        # Add conversation history
        for msg in conversation_history[-10:]:  # Last 10 messages for context
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "user":
                messages.append(HumanMessage(content=content))
            elif role == "assistant":
                messages.append(AIMessage(content=content))
        
        # Add current user message
        messages.append(HumanMessage(content=user_message))
        
        # Bind tools to the LLM
        try:
            bound_model = provider.client.bind_tools(self.langchain_tools)
            
            # Invoke the model
            response = bound_model.invoke(messages)
            
            # Handle tool calls if any
            tool_calls = getattr(response, 'tool_calls', None) or []
            if tool_calls:
                # Add the AI response with tool calls to messages
                messages.append(response)
                
                # Execute tools and create ToolMessage responses
                tool_messages = []
                for tool_call in tool_calls:
                    # Extract tool call details
                    if isinstance(tool_call, dict):
                        tool_call_id = tool_call.get("id", "")
                        tool_name = tool_call.get("name", "")
                        tool_args = tool_call.get("args", {})
                    else:
                        tool_call_id = getattr(tool_call, "id", "")
                        tool_name = getattr(tool_call, "name", "")
                        tool_args = getattr(tool_call, "args", {})
                    
                    # Find and execute the tool
                    tool_executed = False
                    tool_result = None
                    
                    for tool in self.langchain_tools:
                        if tool.name == tool_name:
                            try:
                                result = tool.invoke(tool_args)
                                tool_result = result
                                tool_executed = True
                                logger.info(f"Tool {tool_name} executed successfully")
                            except Exception as e:
                                logger.error(f"Tool {tool_name} failed: {e}", exc_info=True)
                                tool_result = {"success": False, "error": str(e)}
                                tool_executed = True
                            break
                    
                    if not tool_executed:
                        logger.warning(f"Tool {tool_name} not found in available tools")
                        tool_result = {"success": False, "error": f"Tool {tool_name} not found"}
                    
                    # Format tool result as JSON string for ToolMessage
                    if isinstance(tool_result, dict):
                        result_text = json.dumps(tool_result, default=str)
                    else:
                        result_text = str(tool_result)
                    
                    # Create ToolMessage with matching tool_call_id
                    tool_message = ToolMessage(
                        content=result_text,
                        tool_call_id=tool_call_id
                    )
                    tool_messages.append(tool_message)
                
                # Add all tool messages to the conversation
                messages.extend(tool_messages)
                
                # Get final response after tool execution
                final_response = bound_model.invoke(messages)
                return self._extract_response_content(final_response)
            else:
                # No tool calls, return direct response
                return self._extract_response_content(response)
        
        except Exception as e:
            logger.error(f"LangChain agent error: {e}", exc_info=True)
            # Fallback to simple LLM call without tools
            try:
                response = provider.client.invoke(messages)
                return self._extract_response_content(response)
            except Exception as e2:
                logger.error(f"Fallback LLM call also failed: {e2}", exc_info=True)
                return "I'm having trouble processing your request. Please try again or contact us directly."

    def _build_system_prompt(self, contact_email: str, contact_name: str) -> str:
        """Build system prompt for the LangChain agent."""
        calendar_status = "connected" if is_calendar_connected(self.tenant) else "not connected"
        
        return f"""You are {self.tenant.name}'s friendly AI booking assistant.

YOUR ROLE:
- Help users schedule meetings with {self.tenant.name}
- Check calendar availability
- Book meetings when all information is provided
- Be professional, warm, and helpful

AVAILABLE TOOLS:
1. check_availability - Check if specific time slots are available
2. book_meeting - Book a meeting when you have all required information

CALENDAR STATUS: {calendar_status}

BOOKING REQUIREMENTS:
- Contact name (full name)
- Contact email (valid email address)
- Meeting purpose (what they want to discuss)
- Preferred time(s) (e.g., "3pm", "tomorrow 2pm", "Monday 10am")
- Duration (default: 30 minutes)

PROVIDED INFORMATION:
- Contact email: {contact_email or "Not provided"}
- Contact name: {contact_name or "Not provided"}

IMPORTANT TIMEZONE NOTE:
Due to timezone differences (UTC vs WAT):
- If user wants a meeting at 2 PM, they should say 1 PM when booking
- If user wants a meeting at 3 PM, they should say 2 PM when booking
- This accounts for the UTC to WAT (West Africa Time) time difference

WORKFLOW - CRITICAL: ALWAYS ASK FOR PERMISSION BEFORE BOOKING:
1. If user asks about availability → Use check_availability tool
2. After checking availability and finding slots available:
   - Report the available times to the user
   - ASK for explicit confirmation: "Shall I go ahead and book it for you?" or "Would you like me to book this time?"
   - DO NOT call book_meeting tool until user explicitly confirms (says "yes", "please", "go ahead", etc.)
3. Only when user explicitly confirms → Use book_meeting tool
4. If information is missing → Ask for the missing piece (one at a time)
5. Be natural and conversational - don't be stiff or robotic

IMPORTANT: Never book a meeting without explicit user confirmation. Always ask first!

RESPONSE STYLE:
- Professional but warm
- Brief and clear (2-3 sentences typically)
- Use emojis sparingly (1-2 max when appropriate)
- Don't repeat information unnecessarily
- Be helpful and solution-oriented"""

    def _format_tool_result(self, tool_result: Dict[str, Any]) -> str:
        """Format tool result as a message for the LLM."""
        tool_name = tool_result.get("tool", "")
        result = tool_result.get("result", {})
        
        if tool_name == "check_availability":
            if result.get("success"):
                slots = result.get("available_slots", [])
                available = [s for s in slots if s.get("available")]
                unavailable = [s for s in slots if not s.get("available")]
                
                if available:
                    times = [s.get("formatted_time", s.get("time", "")) for s in available[:3]]
                    return f"Availability check completed. Available times: {', '.join(times)}"
                else:
                    return "Availability check completed. The requested times are not available. Please suggest alternative times."
            else:
                return f"Availability check failed: {result.get('error', 'Unknown error')}"
        
        elif tool_name == "book_meeting":
            if result.get("success"):
                details = result.get("meeting_details", {})
                time_str = details.get("formatted_start_time", "the requested time")
                return f"Meeting booked successfully for {time_str}. A confirmation email will be sent."
            else:
                return f"Booking failed: {result.get('error', 'Unknown error')}. Please try again with different times."
        
        return f"Tool {tool_name} executed. Result: {result}"

    def _extract_response_content(self, response) -> str:
        """Extract content from LangChain response."""
        if hasattr(response, 'content'):
            return response.content.strip()
        elif isinstance(response, str):
            return response.strip()
        else:
            return str(response).strip()

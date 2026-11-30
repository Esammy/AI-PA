"""
Calendar Meeting Agent - Handles calendar CRUD operations.

Wraps CalendarTool to provide calendar operations with LLM reasoning.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Dict, Any, List

from llm.factory import LLMProviderFactory
from .state import BossChatState, add_error_to_state, add_tool_result
from .monitoring import track_agent_execution, log_tool_execution

logger = logging.getLogger(__name__)


def _clean_email(value) -> str:
    """Return a validated email address, or '' if value isn't one."""
    if not isinstance(value, str) or not value.strip():
        return ""
    from core.input_validation import InputValidationError, validate_email
    try:
        return validate_email(value.strip())
    except InputValidationError:
        return ""


class CalendarMeetingAgent:
    """
    Calendar Meeting Agent for calendar operations.
    
    Responsibilities:
    - List calendar events (today, tomorrow, week, date range)
    - Check availability
    - Book events
    - Update events
    - Delete events
    """
    
    def __init__(self, tenant):
        """
        Initialize calendar meeting agent.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
        self.calendar_tool = None  # Will be initialized lazily
    
    def _get_calendar_tool(self):
        """Lazy initialization of CalendarTool."""
        if self.calendar_tool is None:
            from tools.calendar_tool import CalendarTool
            from tools.base_tool import BaseTool
            self.calendar_tool = CalendarTool(tenant=self.tenant, access_level=BaseTool.ACCESS_BOSS)
        return self.calendar_tool
    
    def run(self, state: BossChatState) -> BossChatState:
        """
        Execute calendar meeting agent.
        
        Args:
            state: Current state
        
        Returns:
            Updated state with calendar_meeting output
        """
        user_message = state.get("user_message", "")
        intent = state.get("intent", "")
        
        logger.info(f"Calendar meeting agent processing: intent={intent}")
        
        # Get metrics from state if available
        metrics = state.get("metadata", {}).get("metrics")
        
        try:
            # Track execution time
            if metrics:
                exec_context = track_agent_execution(metrics, "calendar_meeting_agent", state)
            else:
                from contextlib import nullcontext
                exec_context = nullcontext()
            
            with exec_context:
                # Determine operation based on intent and message
                operation = self._determine_operation(user_message, intent)
                
                # Execute operation
                result = self._execute_operation(operation, user_message, state)
                
                # Update state
                state["agent_outputs"]["calendar_meeting"] = result
                
                # Add tool result
                if result.get("success"):
                    state = add_tool_result(state, "calendar", result)
                    # Log tool execution
                    if metrics:
                        log_tool_execution(metrics, "calendar_meeting_agent", "CalendarTool", operation, True)
                else:
                    # Log failed tool execution
                    if metrics:
                        log_tool_execution(metrics, "calendar_meeting_agent", "CalendarTool", operation, False, error=result.get("error"))
                
                logger.info(f"Calendar meeting agent completed: operation={operation}, success={result.get('success')}")
            
            return state
        
        except Exception as e:
            logger.error(f"Calendar meeting agent error: {e}", exc_info=True)
            if metrics:
                metrics.log_error("calendar_meeting_agent", "execution_error", str(e), {"exception": e})
            state = add_error_to_state(state, "calendar_meeting_agent", str(e), "execution_error")
            state["agent_outputs"]["calendar_meeting"] = {
                "status": "failed",
                "error": str(e),
            }
            return state
    
    def _determine_operation(self, user_message: str, intent: str) -> str:
        """
        Determine which calendar operation to perform.
        
        Args:
            user_message: User's message
            intent: Classified intent
        
        Returns:
            Operation name: "list", "check_availability", "book_event", "update", "delete"
        """
        msg_lower = user_message.lower()
        
        # Map intent to operation
        if intent == "book_meeting":
            return "book_event"
        elif intent == "update_meeting":
            return "update"
        elif intent == "delete_meeting":
            return "delete"
        elif intent == "calendar_query":
            # Check if it's availability or list
            if any(kw in msg_lower for kw in ["available", "free", "busy", "can i", "am i"]):
                return "check_availability"
            else:
                return "list"
        else:
            # Default to list
            return "list"
    
    def _execute_operation(
        self,
        operation: str,
        user_message: str,
        state: BossChatState,
    ) -> Dict[str, Any]:
        """
        Execute the determined calendar operation.
        
        Args:
            operation: Operation to perform
            user_message: User's message
            state: Current state
        
        Returns:
            Operation result
        """
        calendar_tool = self._get_calendar_tool()
        
        if operation == "list":
            return self._handle_list(user_message, calendar_tool)
        elif operation == "check_availability":
            return self._handle_check_availability(user_message, calendar_tool)
        elif operation == "book_event":
            return self._handle_book_event(user_message, calendar_tool, state)
        elif operation == "update":
            return self._handle_update(user_message, calendar_tool, state)
        elif operation == "delete":
            return self._handle_delete(user_message, calendar_tool, state)
        else:
            return {
                "action": operation,
                "status": "failed",
                "error": f"Unknown operation: {operation}",
            }
    
    def _handle_list(self, user_message: str, calendar_tool) -> Dict[str, Any]:
        """Handle list operation."""
        msg_lower = user_message.lower()
        
        if "today" in msg_lower:
            result = calendar_tool.list_today()
        elif "tomorrow" in msg_lower:
            result = calendar_tool.list_tomorrow()
        elif "week" in msg_lower or "this week" in msg_lower:
            result = calendar_tool.list_week()
        else:
            # Default to today
            result = calendar_tool.list_today()
        
        return {
            "action": "list",
            "status": "success" if result.get("success") else "failed",
            "events": result.get("events", []),
            "count": result.get("count", 0),
            "error": result.get("error"),
        }
    
    def _handle_check_availability(self, user_message: str, calendar_tool) -> Dict[str, Any]:
        """Handle availability check."""
        try:
            # Extract time preferences from user message using LLM
            extracted = self._extract_availability_data(user_message)
            
            if not extracted.get("preferred_times"):
                return {
                    "action": "check_availability",
                    "status": "failed",
                    "error": "Could not extract time preferences from your message. Please specify when you'd like to check availability.",
                }
            
            preferred_times = extracted["preferred_times"]
            duration_minutes = extracted.get("duration_minutes", 30)
            
            # Check availability
            result = calendar_tool.check_availability(
                preferred_times=preferred_times,
                duration_minutes=duration_minutes,
            )
            
            return {
                "action": "check_availability",
                "status": "success" if result.get("success") else "failed",
                "available_slots": result.get("available_slots", []),
                "error": result.get("error"),
            }
        except Exception as e:
            logger.error(f"Failed to check availability: {e}", exc_info=True)
            return {
                "action": "check_availability",
                "status": "failed",
                "error": f"Failed to check availability: {str(e)}",
            }
    
    def _extract_availability_data(self, user_message: str) -> Dict[str, Any]:
        """Extract availability check data from user message."""
        system_prompt = """You are a data extraction assistant for calendar availability checks.

Extract time preferences and duration from the user's message.

Return ONLY valid JSON with these fields:
{
  "preferred_times": ["List of time expressions like '3pm', 'tomorrow 3pm', 'Monday 10am'] or [],
  "duration_minutes": 30
}

CRITICAL RULES:
1. Extract ALL time expressions mentioned
2. Default duration_minutes to 30 if not specified
3. Be generous with time extraction - "3pm", "tomorrow at 3", "next Monday 10am" are all valid

Respond with ONLY the JSON object, no markdown, no explanation."""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"User message: {user_message}\n\nExtract availability check data:",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.1,
            )
            
            content = response.content.strip()
            if content.startswith("```"):
                content = re.sub(r"```(?:json)?\n?", "", content).strip()
                content = re.sub(r"```\s*$", "", content).strip()
            
            extracted = json.loads(content)
            extracted.setdefault("preferred_times", [])
            extracted.setdefault("duration_minutes", 30)
            
            return extracted
        except Exception as e:
            logger.error(f"Failed to extract availability data: {e}", exc_info=True)
            return {"preferred_times": [], "duration_minutes": 30}
    
    def _handle_book_event(
        self,
        user_message: str,
        calendar_tool,
        state: BossChatState,
    ) -> Dict[str, Any]:
        """Handle book event operation."""
        try:
            # Extract booking details from user message using LLM
            conversation_history = state.get("conversation_history", [])
            extracted = self._extract_booking_data(user_message, conversation_history)
            
            # Check if we have all required fields
            required_fields = ["contact_name", "contact_email", "meeting_purpose", "preferred_times"]
            missing_fields = [field for field in required_fields if not extracted.get(field)]
            
            if missing_fields:
                return {
                    "action": "book_event",
                    "status": "failed",
                    "error": f"Missing required information: {', '.join(missing_fields)}. Please provide all details.",
                    "missing_fields": missing_fields,
                    "needs_invitation": False,
                }

            # LLM output is untrusted: validate addresses before inviting anyone.
            contact_email = _clean_email(extracted["contact_email"])
            if not contact_email:
                return {
                    "action": "book_event",
                    "status": "failed",
                    "error": f"'{extracted['contact_email']}' is not a valid email address.",
                    "missing_fields": ["contact_email"],
                    "needs_invitation": False,
                }
            extracted["contact_email"] = contact_email
            
            # Book the event
            result = calendar_tool.book_event(
                contact_name=extracted["contact_name"],
                contact_email=extracted["contact_email"],
                meeting_purpose=extracted["meeting_purpose"],
                preferred_times=extracted["preferred_times"],
                duration_minutes=extracted.get("duration_minutes", 30),
                contact_phone=extracted.get("contact_phone"),
            )
            
            if result.get("success"):
                # Extract meeting details (CalendarTool returns meeting_details dict)
                meeting_details = result.get("meeting_details", {})
                
                # Extract attendee emails for invitation
                # additional_attendees may be null or a bare string in LLM
                # output: extend(None) raised TypeError *after* the event was
                # booked (user told "Failed"), and a string added single
                # characters as "emails".
                additional = extracted.get("additional_attendees") or []
                if isinstance(additional, str):
                    additional = [additional]
                if not isinstance(additional, list):
                    additional = []
                attendee_emails = list(dict.fromkeys(
                    email for email in (
                        _clean_email(e) for e in [extracted["contact_email"], *additional]
                    ) if email
                ))
                
                return {
                    "action": "book_event",
                    "status": "success",
                    "event_id": meeting_details.get("event_id") or result.get("event_id"),
                    "google_event_id": meeting_details.get("google_event_id") or result.get("google_event_id"),
                    "title": meeting_details.get("title") or result.get("title"),
                    "start_time": meeting_details.get("formatted_start_time") or meeting_details.get("start_time") or result.get("start_time"),
                    "start_time_iso": meeting_details.get("start_time") or result.get("start_time_iso"),
                    "end_time_iso": meeting_details.get("end_time") or result.get("end_time_iso"),
                    "meet_link": meeting_details.get("meet_link") or result.get("meet_link"),
                    "attendee_emails": attendee_emails,
                    "needs_invitation": True,  # Always send invitation when booking succeeds
                    "success": True,
                }
            else:
                return {
                    "action": "book_event",
                    "status": "failed",
                    "error": result.get("message") or result.get("error"),
                    "needs_invitation": False,
                    "success": False,
                }
        except Exception as e:
            logger.error(f"Failed to book event: {e}", exc_info=True)
            return {
                "action": "book_event",
                "status": "failed",
                "error": f"Failed to book event: {str(e)}",
                "needs_invitation": False,
                "success": False,
            }
    
    def _extract_booking_data(
        self,
        user_message: str,
        conversation_history: List[Dict[str, str]],
    ) -> Dict[str, Any]:
        """Extract booking data from user message and conversation history."""
        # Build conversation context
        messages = []
        for msg in conversation_history[-10:]:  # Last 10 for context
            messages.append(f"{msg.get('role', 'user').title()}: {msg.get('content', '')}")
        messages.append(f"User: {user_message}")
        
        context = "\n".join(messages)
        
        system_prompt = f"""You are a data extraction assistant for {self.tenant.name or 'the boss'}'s booking system.

Extract booking information from the conversation. Be intelligent about single-turn requests.

For example, if someone says "Book a meeting with John Doe (john@email.com) tomorrow at 3pm to discuss the project", extract ALL information from that message.

Return ONLY valid JSON with these fields:
{{
  "contact_name": "Full name or null",
  "contact_email": "Valid email or null",
  "meeting_purpose": "What they want to discuss or null",
  "preferred_times": ["List of time expressions like '3pm', 'tomorrow 3pm', 'Monday 10am'] or [],
  "duration_minutes": 30,
  "contact_phone": "Phone number or null",
  "additional_attendees": ["List of additional email addresses mentioned"] or []
}}

CRITICAL RULES:
1. Extract from the ENTIRE conversation, not just the last message
2. If multiple people are mentioned, extract all their emails into additional_attendees
3. Be generous with time extraction - "3pm", "tomorrow at 3", "next Monday 10am" are all valid
4. Extract email addresses from the text (look for patterns like "email@domain.com" or "name (email@domain.com)")

Respond with ONLY the JSON object, no markdown, no explanation."""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"Conversation:\n{context}\n\nExtract booking data:",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.1,
            )
            
            content = response.content.strip()
            if content.startswith("```"):
                content = re.sub(r"```(?:json)?\n?", "", content).strip()
                content = re.sub(r"```\s*$", "", content).strip()
            
            extracted = json.loads(content)
            extracted.setdefault("duration_minutes", 30)
            extracted.setdefault("preferred_times", [])
            extracted.setdefault("additional_attendees", [])
            
            return extracted
        except Exception as e:
            logger.error(f"Failed to extract booking data: {e}", exc_info=True)
            return {
                "contact_name": None,
                "contact_email": None,
                "meeting_purpose": None,
                "preferred_times": [],
                "duration_minutes": 30,
                "additional_attendees": [],
            }
    
    def _handle_update(
        self,
        user_message: str,
        calendar_tool,
        state: BossChatState,
    ) -> Dict[str, Any]:
        """Handle update operation."""
        try:
            # Extract update details from user message using LLM
            extracted = self._extract_update_data(user_message, state)
            
            if not extracted.get("event_id"):
                return {
                    "action": "update",
                    "status": "failed",
                    "error": "Could not identify which event to update. Please specify the event.",
                    "needs_update_notification": False,
                }
            
            # Note: update_event is not yet fully implemented in CalendarTool
            # This is a placeholder that will work once CalendarTool.update_event is complete
            result = calendar_tool.update_event(
                event_id=extracted["event_id"],
                title=extracted.get("title"),
                description=extracted.get("description"),
                start_time=extracted.get("start_time"),
                end_time=extracted.get("end_time"),
            )
            
            if result.get("success"):
                # Extract attendee emails for update notification
                attendee_emails = extracted.get("attendee_emails", [])
                
                return {
                    "action": "update",
                    "status": "success",
                    "event_id": extracted["event_id"],
                    "attendee_emails": attendee_emails,
                    "needs_update_notification": True,
                    "success": True,
                }
            else:
                return {
                    "action": "update",
                    "status": "failed",
                    "error": result.get("message") or result.get("error"),
                    "needs_update_notification": False,
                    "success": False,
                }
        except Exception as e:
            logger.error(f"Failed to update event: {e}", exc_info=True)
            return {
                "action": "update",
                "status": "failed",
                "error": f"Failed to update event: {str(e)}",
                "needs_update_notification": False,
                "success": False,
            }
    
    def _extract_update_data(self, user_message: str, state: BossChatState) -> Dict[str, Any]:
        """Extract update data from user message."""
        # Get recent events for context
        calendar_tool = self._get_calendar_tool()
        recent_events_result = calendar_tool.list_today()
        recent_events = recent_events_result.get("events", [])[:5]  # Last 5 events
        
        events_context = "\n".join([
            f"- {evt.get('title', 'Untitled')} ({evt.get('start_time', 'unknown time')}) [ID: {evt.get('id', 'unknown')}]"
            for evt in recent_events
        ])
        
        system_prompt = """You are a data extraction assistant for calendar event updates.

Extract update information from the user's message.

Return ONLY valid JSON with these fields:
{
  "event_id": "Event ID or null (try to match from recent events)",
  "title": "New title or null",
  "description": "New description or null",
  "start_time": "New start time expression or null",
  "end_time": "New end time expression or null",
  "attendee_emails": ["List of attendee emails to notify"] or []
}

CRITICAL RULES:
1. Try to identify which event to update from context or recent events
2. Only include fields that the user wants to change
3. Extract time expressions like "3pm", "tomorrow 3pm", "Monday 10am"

Recent events:
{events_context}

Respond with ONLY the JSON object, no markdown, no explanation.""".replace("{events_context}", events_context or "No recent events")  # not .format(): the template has literal JSON braces

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"User message: {user_message}\n\nExtract update data:",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.1,
            )
            
            content = response.content.strip()
            if content.startswith("```"):
                content = re.sub(r"```(?:json)?\n?", "", content).strip()
                content = re.sub(r"```\s*$", "", content).strip()
            
            extracted = json.loads(content)
            extracted.setdefault("attendee_emails", [])
            
            return extracted
        except Exception as e:
            logger.error(f"Failed to extract update data: {e}", exc_info=True)
            return {"event_id": None, "attendee_emails": []}
    
    def _handle_delete(
        self,
        user_message: str,
        calendar_tool,
        state: BossChatState,
    ) -> Dict[str, Any]:
        """Handle delete operation."""
        try:
            # Extract delete details from user message using LLM
            extracted = self._extract_delete_data(user_message, state)
            
            if not extracted.get("event_id"):
                return {
                    "action": "delete",
                    "status": "failed",
                    "error": "Could not identify which event to delete. Please specify the event.",
                    "needs_cancellation_notification": False,
                }
            
            # Get event details before deletion to extract attendee emails
            event_details = None
            try:
                # Try to get event details (if implemented)
                event_details_result = calendar_tool.get_event_details(extracted["event_id"])
                if event_details_result.get("success"):
                    event_details = event_details_result
            except Exception:
                pass
            
            # Note: delete_event is not yet fully implemented in CalendarTool
            # This is a placeholder that will work once CalendarTool.delete_event is complete
            result = calendar_tool.delete_event(extracted["event_id"])
            
            if result.get("success"):
                # Extract attendee emails for cancellation notification
                attendee_emails = []
                if event_details:
                    attendee_emails = event_details.get("attendees", [])
                attendee_emails.extend(extracted.get("attendee_emails", []))
                
                return {
                    "action": "delete",
                    "status": "success",
                    "event_id": extracted["event_id"],
                    "attendee_emails": list(set(attendee_emails)),  # Remove duplicates
                    "needs_cancellation_notification": True,
                    "success": True,
                }
            else:
                return {
                    "action": "delete",
                    "status": "failed",
                    "error": result.get("message") or result.get("error"),
                    "needs_cancellation_notification": False,
                    "success": False,
                }
        except Exception as e:
            logger.error(f"Failed to delete event: {e}", exc_info=True)
            return {
                "action": "delete",
                "status": "failed",
                "error": f"Failed to delete event: {str(e)}",
                "needs_cancellation_notification": False,
                "success": False,
            }
    
    def _extract_delete_data(self, user_message: str, state: BossChatState) -> Dict[str, Any]:
        """Extract delete data from user message."""
        # Get recent events for context
        calendar_tool = self._get_calendar_tool()
        recent_events_result = calendar_tool.list_today()
        recent_events = recent_events_result.get("events", [])[:5]  # Last 5 events
        
        events_context = "\n".join([
            f"- {evt.get('title', 'Untitled')} ({evt.get('start_time', 'unknown time')}) [ID: {evt.get('id', 'unknown')}]"
            for evt in recent_events
        ])
        
        system_prompt = """You are a data extraction assistant for calendar event deletions.

Extract deletion information from the user's message.

Return ONLY valid JSON with these fields:
{
  "event_id": "Event ID or null (try to match from recent events)",
  "attendee_emails": ["List of attendee emails to notify"] or []
}

CRITICAL RULES:
1. Try to identify which event to delete from context or recent events
2. Look for keywords like "cancel", "delete", "remove" followed by event description

Recent events:
{events_context}

Respond with ONLY the JSON object, no markdown, no explanation.""".replace("{events_context}", events_context or "No recent events")  # not .format(): the template has literal JSON braces

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"User message: {user_message}\n\nExtract deletion data:",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.1,
            )
            
            content = response.content.strip()
            if content.startswith("```"):
                content = re.sub(r"```(?:json)?\n?", "", content).strip()
                content = re.sub(r"```\s*$", "", content).strip()
            
            extracted = json.loads(content)
            extracted.setdefault("attendee_emails", [])
            
            return extracted
        except Exception as e:
            logger.error(f"Failed to extract delete data: {e}", exc_info=True)
            return {"event_id": None, "attendee_emails": []}



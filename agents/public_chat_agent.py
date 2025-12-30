"""
Public Chat Agent - Optimized for intelligent meeting booking.

Key Improvements:
- LLM-driven intent detection and data extraction
- Smart single-turn booking (detects intent + details in one message)
- Natural conversation flow without hardcoded responses
- Efficient tool usage with proper error handling
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from concurrent.futures import ThreadPoolExecutor

from django.utils import timezone

from llm.factory import LLMProviderFactory
from tenancy.models import Conversation
from tools import CalendarTool, EmailTool
from core.input_validation import (
    validate_message,
    validate_email,
    validate_name,
    InputValidationError,
)

from .base_agent import BaseAgent

logger = logging.getLogger(__name__)

# Constants
DEFAULT_MEETING_DURATION = 30
HISTORY_LIMIT = 15
EMAIL_POOL_WORKERS = 2


@dataclass
class ExecuteResult:
    success: bool
    response: str
    conversation_id: Optional[str] = None
    needs_more_info: bool = True
    structured_data: Optional[Dict[str, Any]] = None
    agent_results: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class PublicChatAgent(BaseAgent):
    """
    Intelligent Public Chat Agent for meeting bookings.
    
    Uses LLM for:
    - Natural conversation handling
    - Smart intent detection (single or multi-turn)
    - Data extraction from context
    - Response generation
    """

    def __init__(self, tenant, conversation_id: Optional[str] = None, **kwargs):
        super().__init__(tenant, **kwargs)
        self.conversation_id = conversation_id
        self.conversation: Optional[Conversation] = None
        
        self.tools = {
            "calendar": CalendarTool(tenant=tenant, access_level="public"),
            "email": EmailTool(tenant=tenant, access_level="public"),
        }
        
        self._email_executor = ThreadPoolExecutor(max_workers=EMAIL_POOL_WORKERS)
        self._load_conversation()

    def _load_conversation(self) -> None:
        """Load existing conversation if ID provided."""
        if not self.conversation_id:
            return
        
        try:
            self.conversation = Conversation.objects.for_tenant(self.tenant).get(
                id=self.conversation_id
            )
        except Conversation.DoesNotExist:
            logger.warning(f"Conversation {self.conversation_id} not found")
            self.conversation = None
        except Exception as e:
            logger.error(f"Failed to load conversation: {e}")
            self.conversation = None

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
        contact_email = self._safe_validate_email(input_data.get("contact_email", ""))
        contact_name = self._safe_validate_name(input_data.get("contact_name", ""))

        # Create conversation if needed
        is_new_conversation = False
        if not self.conversation:
            is_new_conversation = True
            self.conversation = Conversation.objects.create(
                tenant=self.tenant,
                channel=Conversation.CHANNEL_CHAT,
                subject="Meeting Booking Chat",
                transcript=f"User: {user_message}",
                agent_role="public_assistant",
            )
            self.conversation_id = str(self.conversation.id)

        try:
            # Get conversation history
            history = self._get_conversation_history()
            
            # 🆕 If this is a new conversation, return welcome message first
            if is_new_conversation and not history:
                welcome_message = (
                    f"👋 Welcome! I'm {self.tenant.name}'s AI assistant. I'm here to help you schedule meetings.\n\n"
                    "⏰ **Important Timezone Notice:**\n"
                    "Due to timezone differences (UTC vs WAT), for example:\n"
                    "- If you want a meeting at **2 PM**, please say **1 PM** when booking\n"
                    "- If you want a meeting at **3 PM**, please say **2 PM** when booking\n"
                    "- This accounts for the UTC to WAT (West Africa Time) time difference\n\n"
                    "How can I help you today? You can ask me to:\n"
                    "• Check availability\n"
                    "• Book a meeting\n"
                )
                
                # Store welcome message in conversation
                self._update_conversation("", welcome_message)
                
                return {
                    "success": True,
                    "response": welcome_message,
                    "conversation_id": self.conversation_id,
                    "needs_more_info": True,
                    "structured_data": {},
                    "agent_results": {},
                    "is_welcome": True,
                }
            
            # Process message with LLM
            result = self._process_message(
                user_message=user_message,
                conversation_history=history,
                contact_email=contact_email,
                contact_name=contact_name,
            )
            
            # Update conversation
            self._update_conversation(user_message, result["response"])
            
            return {
                "success": True,
                "response": result["response"],
                "conversation_id": self.conversation_id,
                "needs_more_info": result.get("needs_more_info", True),
                "structured_data": result.get("structured_data"),
                "agent_results": result.get("agent_results", {}),
            }
        
        except Exception as e:
            logger.error(f"Public chat agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "conversation_id": self.conversation_id,
                "response": "I encountered an error. Please try again or contact us directly.",
            }

    def _safe_validate_email(self, email: str) -> str:
        """Validate email, return empty string if invalid."""
        if not email:
            return ""
        try:
            return validate_email(email)
        except InputValidationError:
            logger.debug(f"Invalid email provided: {email}")
            return ""

    def _safe_validate_name(self, name: str) -> str:
        """Validate name, return empty string if invalid."""
        if not name:
            return ""
        try:
            return validate_name(name)
        except InputValidationError:
            logger.debug(f"Invalid name provided: {name}")
            return ""

    def _get_conversation_history(self) -> List[Dict[str, str]]:
        """Get structured conversation history."""
        if not self.conversation:
            return []
        
        # Use structured messages if available
        if hasattr(self.conversation, "messages") and self.conversation.messages:
            return [
                {"role": msg["role"], "content": msg["content"]}
                for msg in self.conversation.messages[-HISTORY_LIMIT:]
                if msg.get("content")
            ]
        
        # Fallback: parse transcript
        transcript = (self.conversation.transcript or "").strip()
        if not transcript:
            return []
        
        messages = []
        for part in transcript.split("\n\n")[-HISTORY_LIMIT:]:
            part = part.strip()
            if part.startswith("User:"):
                content = part[5:].strip()
                if content:
                    messages.append({"role": "user", "content": content})
            elif part.startswith("Assistant:"):
                content = part[10:].strip()
                if content:
                    messages.append({"role": "assistant", "content": content})
        
        return messages

    def _process_message(
        self,
        user_message: str,
        conversation_history: List[Dict[str, str]],
        contact_email: str,
        contact_name: str,
    ) -> Dict[str, Any]:
        """
        Process user message using LLM-driven approach.
        
        Flow:
        1. Extract structured data from entire conversation
        2. Check availability if times are mentioned
        3. Attempt booking ONLY if availability check passed
        4. Generate intelligent response
        """
        # Extract structured booking data using LLM
        structured_data = self._extract_booking_data(
            conversation_history=conversation_history,
            current_message=user_message,
            provided_email=contact_email,
            provided_name=contact_name,
        )
        
        agent_results = {}
        availability_info = None
        
        # CRITICAL FIX: Check availability BEFORE attempting to book
        if structured_data.get("preferred_times") and self._is_calendar_connected():
            try:
                availability_result = self._check_availability(
                    times=structured_data["preferred_times"],
                    duration=structured_data.get("duration_minutes", DEFAULT_MEETING_DURATION),
                )
                agent_results["availability"] = availability_result
                availability_info = availability_result
                
                # CRITICAL: Only set ready_for_booking to True if at least one slot is available
                if availability_result and availability_result.get("success"):
                    slots = availability_result.get("available_slots", [])
                    has_available_slot = any(s.get("available") for s in slots if s)
            except Exception as e:
                logger.error(f"Error checking availability: {e}", exc_info=True)
                availability_result = {
                    "success": False,
                    "error": str(e)
                }
                agent_results["availability"] = availability_result
                availability_info = availability_result
                
                if not has_available_slot:
                    # No available slots - force ready_for_booking to False
                    structured_data["ready_for_booking"] = False
        
        # If asking for availability without specific times, suggest common slots
        if self._is_availability_query(user_message) and not structured_data.get("preferred_times"):
            common_slots = self._generate_common_slots()
            availability_result = self._check_availability(
                times=common_slots,
                duration=structured_data.get("duration_minutes", DEFAULT_MEETING_DURATION),
            )
            agent_results["availability"] = availability_result
            availability_info = availability_result
        
        # Attempt booking ONLY if ready AND availability was checked AND slot is available
        booking_result = None
        if structured_data.get("ready_for_booking"):
            # Double-check that we verified availability and found an available slot
            if availability_info and availability_info.get("success"):
                slots = availability_info.get("available_slots", [])
                available_slots = [s for s in slots if s.get("available")]
                
                if available_slots:
                    # Book using the first available slot
                    try:
                        booking_result = self._attempt_booking(structured_data)
                        agent_results["booking"] = booking_result
                    except Exception as e:
                        logger.error(f"Error attempting booking: {e}", exc_info=True)
                        booking_result = {
                            "success": False,
                            "error": str(e)
                        }
                        agent_results["booking"] = booking_result
                    
                    # Send confirmation email if booking succeeded
                    # CRITICAL: Only send email if booking actually succeeded AND has valid meeting details
                    if booking_result and booking_result.get("success"):
                        meeting_details = booking_result.get("meeting_details") or {}
                        
                        # Validate that meeting details are present and include required fields
                        if meeting_details and meeting_details.get("event_id"):
                            email = structured_data.get("contact_email")
                            name = structured_data.get("contact_name")
                            
                            if email:
                                logger.info(
                                    f"Sending confirmation email for successful booking: "
                                    f"event_id={meeting_details.get('event_id')}, "
                                    f"time={meeting_details.get('formatted_start_time', 'TBD')}"
                                )
                                self._send_confirmation_async(email, name, meeting_details, agent_results)
                            else:
                                logger.warning("Booking succeeded but no email provided, skipping confirmation email")
                        else:
                            logger.error(
                                f"Booking reported success but missing meeting details or event_id. "
                                f"Not sending confirmation email. booking_result: {booking_result}"
                            )
                else:
                    # No available slots - don't attempt booking
                    booking_result = {
                        "success": False,
                        "error": "Requested time slot is not available"
                    }
                    agent_results["booking"] = booking_result
        
        # Generate intelligent response using LLM
        response = self._generate_intelligent_response(
            user_message=user_message,
            conversation_history=conversation_history,
            structured_data=structured_data,
            availability_info=availability_info,
            booking_result=booking_result,
        )
        
        return {
            "response": response,
            "needs_more_info": not structured_data.get("ready_for_booking", False),
            "structured_data": structured_data,
            "agent_results": agent_results,
        }

    def _extract_booking_data(
        self,
        conversation_history: List[Dict[str, str]],
        current_message: str,
        provided_email: str,
        provided_name: str,
    ) -> Dict[str, Any]:
        """
        Use LLM to extract structured booking data from conversation.
        
        This handles single-turn and multi-turn scenarios intelligently.
        """
        # Build conversation context
        messages = []
        for msg in conversation_history[-10:]:  # Last 10 for context
            messages.append(f"{msg['role'].title()}: {msg['content']}")
        messages.append(f"User: {current_message}")
        
        context = "\n".join(messages)
        
        # Build extraction prompt
        system_prompt = f"""You are a data extraction assistant for {self.tenant.name}'s booking system.

Extract booking information from the conversation. Be intelligent about single-turn requests.

For example, if someone says "Hi, I'm John Doe (john@email.com), I'd like to book a meeting tomorrow at 3pm to discuss the new project", extract ALL information from that ONE message.

Return ONLY valid JSON with these fields:
{{
  "contact_name": "Full name or null",
  "contact_email": "Valid email or null",
  "meeting_purpose": "What they want to discuss or null",
  "preferred_times": ["List of time expressions like '3pm', 'tomorrow 3pm', 'Monday 10am'] or [],
  "duration_minutes": 30,
  "intent": "booking_request" | "availability_query" | "general_inquiry" | "greeting",
  "ready_for_booking": true only if you have: name, email, purpose, AND at least one preferred time
}}

CRITICAL RULES:
1. Extract from the ENTIRE conversation, not just the last message
2. If email or name was provided in earlier messages, include them
3. Be generous with time extraction - "3pm", "tomorrow at 3", "next Monday 10am" are all valid
4. ready_for_booking = true ONLY if ALL required fields are present: name, email, purpose, preferred_times
5. If user says "Hi, I want to book..." with all details, extract everything and set ready_for_booking = true

Additional context:
- Provided email from form: {provided_email or "none"}
- Provided name from form: {provided_name or "none"}

Respond with ONLY the JSON object, no markdown, no explanation."""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"Conversation:\n{context}\n\nExtract booking data:",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.1,  # Very low for consistent extraction
            )
            
            # Parse JSON response
            content = response.content.strip()
            
            # Remove markdown code blocks if present
            if content.startswith("```"):
                content = re.sub(r"```(?:json)?\n?", "", content).strip()
            
            extracted = json.loads(content)
            
            # Merge provided data if not already extracted
            if provided_email and not extracted.get("contact_email"):
                extracted["contact_email"] = provided_email
            if provided_name and not extracted.get("contact_name"):
                extracted["contact_name"] = provided_name
            
            # Ensure defaults
            extracted.setdefault("duration_minutes", DEFAULT_MEETING_DURATION)
            extracted.setdefault("preferred_times", [])
            extracted.setdefault("intent", "general_inquiry")
            extracted.setdefault("ready_for_booking", False)
            
            # 🆕 CHECK FOR AMBIGUOUS DATES
            preferred_times = extracted.get("preferred_times", [])
            ambiguous_dates = []
            
            for time_str in preferred_times[:]:  # Copy to allow modification
                parsed = self._parse_time_str_with_ambiguity_check(time_str)
                if isinstance(parsed, dict) and parsed.get("ambiguous"):
                    ambiguous_dates.append(parsed)
                    preferred_times.remove(time_str)  # Remove ambiguous time
            
            if ambiguous_dates:
                # Store ambiguity info for LLM to ask clarification
                extracted["ambiguous_dates"] = ambiguous_dates
                extracted["ready_for_booking"] = False  # Can't book until clarified
            
            # Validate ready_for_booking logic
            required_fields = ["contact_name", "contact_email", "meeting_purpose", "preferred_times"]
            has_all_required = all(
                extracted.get(field) for field in required_fields
            ) and len(extracted.get("preferred_times", [])) > 0
            
            extracted["ready_for_booking"] = has_all_required
            
            return extracted
        
        except Exception as e:
            logger.error(f"Booking data extraction failed: {e}", exc_info=True)
            
            # Fallback to basic extraction
            return {
                "contact_name": provided_name or None,
                "contact_email": provided_email or None,
                "meeting_purpose": None,
                "preferred_times": [],
                "duration_minutes": DEFAULT_MEETING_DURATION,
                "intent": "general_inquiry",
                "ready_for_booking": False,
            }
    
    def _parse_time_str_with_ambiguity_check(self, time_str: str) -> datetime | dict | None:
        """Helper to parse time and detect ambiguity."""
        from agents.calendar_agent import CalendarAgent
        calendar_agent = CalendarAgent(self.tenant)
        return calendar_agent._parse_time_in_user_timezone(time_str)

    def _is_availability_query(self, message: str) -> bool:
        """Check if user is asking about availability."""
        msg_lower = message.lower()
        keywords = [
            "available", "availability", "free", "what time", "when can",
            "what times", "when are you", "when is", "open slots"
        ]
        return any(kw in msg_lower for kw in keywords)

    def _is_calendar_connected(self) -> bool:
        """Check if Google Calendar is connected."""
        try:
            from tenancy.models import ServiceConnection
            return ServiceConnection.objects.filter(
                tenant=self.tenant,
                service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
                is_active=True,
            ).exists()
        except Exception as e:
            logger.error(f"Failed to check calendar connection: {e}")
            return False

    def _generate_common_slots(self) -> List[str]:
        """Generate common time slots for availability checks."""
        common_times = ["9am", "10am", "11am", "2pm", "3pm", "4pm"]
        
        # Get timezone
        try:
            tz = self.tenant.get_timezone() if callable(getattr(self.tenant, "get_timezone", None)) else timezone.get_current_timezone()
        except:
            tz = timezone.get_current_timezone()
        
        tomorrow = timezone.now().astimezone(tz) + timedelta(days=1)
        
        return [f"tomorrow {time}" for time in common_times]

    def _check_availability(
        self, 
        times: List[str], 
        duration: int
    ) -> Dict[str, Any]:
        """Check availability for given times."""
        if not self._is_calendar_connected():
            return {
                "success": False,
                "error": "Calendar not connected"
            }
        
        try:
            return self.tools["calendar"].check_availability(
                preferred_times=times,
                duration_minutes=duration,
            )
        except Exception as e:
            logger.error(f"Availability check failed: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e)
            }

    def _attempt_booking(self, structured_data: Dict[str, Any]) -> Dict[str, Any]:
        """Attempt to book a meeting with provided data."""
        # Validate required fields
        required = ["contact_name", "contact_email", "meeting_purpose", "preferred_times"]
        missing = [k for k in required if not structured_data.get(k)]
        
        if missing:
            return {
                "success": False,
                "error": f"Missing: {', '.join(missing)}"
            }
        
        if not self._is_calendar_connected():
            return {
                "success": False,
                "error": "Calendar not connected"
            }
        
        try:
            return self.tools["calendar"].book_event(
                contact_name=structured_data["contact_name"],
                contact_email=structured_data["contact_email"],
                meeting_purpose=structured_data["meeting_purpose"],
                preferred_times=structured_data["preferred_times"],
                duration_minutes=structured_data.get("duration_minutes", DEFAULT_MEETING_DURATION),
            )
        except Exception as e:
            logger.error(f"Booking failed: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e)
            }

    def _send_confirmation_async(
        self,
        to_email: str,
        to_name: Optional[str],
        meeting_details: Dict[str, Any],
        agent_results: Dict[str, Any],
    ) -> None:
        """Send confirmation email asynchronously."""
        def _send():
            try:
                result = self.tools["email"].send_confirmation(
                    to_email=to_email,
                    to_name=to_name or "",
                    meeting_details=meeting_details
                )
                agent_results["email"] = result
            except Exception as e:
                logger.error(f"Email send failed: {e}", exc_info=True)
                agent_results["email"] = {"success": False, "error": str(e)}
        
        try:
            self._email_executor.submit(_send)
        except Exception as e:
            logger.error(f"Failed to schedule email: {e}")

    def _determine_workflow_state(
        self,
        structured_data: Dict[str, Any],
        availability_info: Optional[Dict[str, Any]],
        booking_result: Optional[Dict[str, Any]],
    ) -> str:
        """
        Determine the current workflow state based on what has happened.
        
        Returns a state string that guides the response generation.
        """
        # Priority 1: Booking result (highest priority - action already taken)
        if booking_result:
            if booking_result.get("success"):
                return "BOOKING_SUCCEEDED"
            else:
                return "BOOKING_FAILED"
        
        # Priority 2: Availability checked
        if availability_info:
            if availability_info.get("success"):
                slots = availability_info.get("available_slots", [])
                available_slots = [s for s in slots if s.get("available")]
                
                if available_slots:
                    # Has available slots
                    return "AVAILABILITY_CHECKED_HAS_SLOTS"
                else:
                    # No available slots
                    return "AVAILABILITY_CHECKED_NO_SLOTS"
            else:
                # Availability check failed (calendar not connected, etc.)
                return "CALENDAR_NOT_CONNECTED"
        
        # Priority 3: Missing information
        required_fields = ["contact_name", "contact_email", "meeting_purpose", "preferred_times"]
        missing_fields = [f for f in required_fields if not structured_data.get(f)]
        
        if missing_fields:
            return "MISSING_INFORMATION"
        
        # Priority 4: Availability query
        intent = structured_data.get("intent", "")
        if intent == "availability_query":
            return "AVAILABILITY_QUERY"
        
        # Priority 5: General inquiry
        if intent == "general_inquiry" or intent == "greeting":
            return "GENERAL_INQUIRY"
        
        # Default: Missing information (safest fallback)
        return "MISSING_INFORMATION"

    def _generate_intelligent_response(
        self,
        user_message: str,
        conversation_history: List[Dict[str, str]],
        structured_data: Dict[str, Any],
        availability_info: Optional[Dict[str, Any]],
        booking_result: Optional[Dict[str, Any]],
    ) -> str:
        """
        Generate intelligent, natural response using LLM.
        
        This replaces all hardcoded templates with context-aware responses.
        """
        # Build context
        messages = []
        for msg in conversation_history[-10:]:
            messages.append(f"{msg['role'].title()}: {msg['content']}")
        messages.append(f"User: {user_message}")
        
        context = "\n".join(messages)
        
        # Build context summary for LLM
        context_info = []
        
        # Add extracted data context
        if structured_data.get("contact_name"):
            context_info.append(f"- Contact name: {structured_data['contact_name']}")
        else:
            context_info.append(f"- Contact name: MISSING")
        if structured_data.get("contact_email"):
            context_info.append(f"- Contact email: {structured_data['contact_email']}")
        else:
            context_info.append(f"- Contact email: MISSING")
        if structured_data.get("meeting_purpose"):
            context_info.append(f"- Meeting purpose: {structured_data['meeting_purpose']}")
        else:
            context_info.append(f"- Meeting purpose: MISSING")
        if structured_data.get("preferred_times"):
            context_info.append(f"- Requested times: {', '.join(structured_data['preferred_times'][:3])}")
        else:
            context_info.append(f"- Requested times: MISSING")
        
        # 🆕 ADD AMBIGUOUS DATE CONTEXT
        if structured_data.get("ambiguous_dates"):
            context_info.append("🔔 AMBIGUOUS DATE DETECTED - MUST ASK USER FOR CLARIFICATION")
            for amb in structured_data["ambiguous_dates"]:
                dates_str = " or ".join([d["formatted"] for d in amb["dates"]])
                context_info.append(f"- User said '{amb['original_time_str']}' which could mean: {dates_str}")
        
        # Add ready_for_booking status
        context_info.append(f"- Ready for booking: {structured_data.get('ready_for_booking', False)}")
        
        # Add availability context (IMPORTANT: This means availability was ALREADY checked)
        if availability_info:
            if availability_info.get("success"):
                context_info.append("✅ AVAILABILITY ALREADY CHECKED")
                slots = availability_info.get("available_slots", [])
                available = [s for s in slots if s.get("available")]
                unavailable = [s for s in slots if not s.get("available")]
                
                if available:
                    times = [s.get("formatted_time", s.get("time", "")) for s in available[:3]]
                    context_info.append(f"- Available times: {', '.join(times)}")
                if unavailable:
                    times = [s.get("formatted_time", s.get("time", "")) for s in unavailable[:3]]
                    context_info.append(f"- Unavailable times: {', '.join(times)}")
                if not available and not unavailable:
                    context_info.append("- No slots found")
            else:
                context_info.append(f"❌ AVAILABILITY CHECK FAILED: {availability_info.get('error', 'Unknown error')}")
        else:
            context_info.append("- Availability: NOT CHECKED YET")
        
        # Add booking result context (IMPORTANT: This means booking was ALREADY attempted)
        if booking_result:
            if booking_result.get("success"):
                context_info.append("✅ BOOKING ALREADY COMPLETED SUCCESSFULLY")
                details = booking_result.get("meeting_details", {})
                context_info.append(f"- Time: {details.get('formatted_start_time', 'TBD')}")
                context_info.append(f"- Duration: {details.get('duration_minutes', DEFAULT_MEETING_DURATION)} minutes")
                if details.get("meet_link"):
                    context_info.append(f"- Google Meet: {details['meet_link']}")
            else:
                context_info.append(f"❌ BOOKING ALREADY ATTEMPTED BUT FAILED: {booking_result.get('error', 'Unknown error')}")
        else:
            context_info.append("- Booking: NOT ATTEMPTED YET")
        
        context_summary = "\n".join(context_info) if context_info else "No additional context"
        
        # Determine current workflow state
        workflow_state = self._determine_workflow_state(
            structured_data, availability_info, booking_result
        )
        
        # Build system prompt with definite workflow
        system_prompt = f"""You are {self.tenant.name}'s friendly booking assistant.

YOUR PERSONALITY:
- Professional but warm and approachable
- Helpful and efficient
- Brief and clear (2-3 sentences typically)
- Occasionally use appropriate emojis (1-2 max)

DEFINITE WORKFLOW - FOLLOW THIS EXACTLY:

CURRENT STATE: {workflow_state}

STATE-SPECIFIC RESPONSE RULES:

1. BOOKING_SUCCEEDED:
   - ✅ Booking has ALREADY been completed successfully
   - DO NOT say you will check availability or book - it's already done
   - Confirm the booking details (time, duration, meeting link if available)
   - Mention that a confirmation email will be sent
   - Be celebratory but brief
   - If user asks to change/cancel, acknowledge and explain next steps

2. BOOKING_FAILED:
   - ❌ Booking was ATTEMPTED but failed
   - DO NOT say you will check availability - it was already checked
   - Explain the specific error clearly
   - Offer specific alternatives (other times, different dates)
   - Be helpful and solution-oriented
   - Ask what other time would work

3. AVAILABILITY_CHECKED_NO_SLOTS:
   - ⚠️ Availability was ALREADY checked - requested times are NOT available
   - DO NOT say you will check availability - it's already been checked
   - Clearly state that the requested times are not available
   - List the unavailable times if provided
   - Suggest alternative times or ask when else would work
   - Be helpful and proactive

4. AVAILABILITY_CHECKED_HAS_SLOTS:
   - ✅ Availability was ALREADY checked - slots ARE available
   - DO NOT say you will check availability - it's already been checked
   - If booking is ready (has all info): Confirm you'll proceed with booking
   - If missing info: State what's available, then ask for missing info
   - List available times clearly
   - Guide user toward completing booking

5. MISSING_INFORMATION:
   - ⚠️ User wants to book but information is missing
   - Identify what's missing (name, email, purpose, or time)
   - Ask for ONE missing piece at a time (prioritize: time > email > name > purpose)
   - Be specific: "What time would work for you?" not "What information do you need?"
   - Don't ask for info you already have

6. AVAILABILITY_QUERY:
   - User is asking about availability without booking yet
   - If availability was checked: Report the results clearly
   - If not checked: Acknowledge and inform about common available times
   - Guide toward booking if they seem interested

7. GENERAL_INQUIRY:
   - User is greeting, asking questions, or not ready to book
   - Respond naturally and helpfully
   - Guide conversation toward booking if appropriate
   - Answer questions about the booking process

8. CALENDAR_NOT_CONNECTED:
   - Calendar system is not available
   - Acknowledge limitation gracefully
   - Suggest alternative contact methods
   - Don't promise availability checks or bookings

CRITICAL PROHIBITIONS:
- NEVER say "I'll check availability" if availability_info is already provided
- NEVER say "I'll book that" if booking_result shows success or failure
- NEVER re-ask for information that's already in the context
- NEVER promise actions that have already been completed
- NEVER contradict what the system has already done

DATE CLARIFICATION RULE:
- If ambiguous_dates is present in CURRENT CONTEXT, you MUST ask user which date they meant
- Be natural: "Just to confirm, did you mean this Monday (Jan 6) or next Monday (Jan 13)?"
- Do NOT proceed with booking until user clarifies
- Use the exact dates and labels provided in the ambiguous_dates context

CURRENT CONTEXT:
{context_summary}

RESPONSE GENERATION:
- Read the CURRENT STATE above
- Follow the STATE-SPECIFIC RESPONSE RULES for that state
- Use the CURRENT CONTEXT to inform your response
- Be natural and conversational, but follow the workflow strictly
- Keep responses concise (2-3 sentences typically)
- If unsure, default to being helpful and asking clarifying questions"""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"Conversation:\n{context}\n\nGenerate appropriate response:",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.7,  # Higher for natural variation
            )
            
            return response.content.strip()
        
        except Exception as e:
            logger.error(f"Response generation failed: {e}", exc_info=True)
            
            # Fallback responses
            if booking_result and booking_result.get("success"):
                details = booking_result.get("meeting_details", {})
                return (
                    f"✅ Great! I've booked your meeting for {details.get('formatted_start_time', 'the requested time')}. "
                    f"A confirmation email will be sent to {structured_data.get('contact_email', 'you')} shortly!"
                )
            
            if booking_result and not booking_result.get("success"):
                return (
                    f"I wasn't able to book that time. {booking_result.get('error', 'Please try a different time.')} "
                    "What other time works for you?"
                )
            
            return f"Thanks for reaching out! I'm here to help you schedule a meeting with {self.tenant.name}. What can I help you with?"

    def _update_conversation(self, user_message: str, assistant_response: str) -> None:
        """Update conversation with new messages."""
        if not self.conversation:
            return
        
        try:
            timestamp = timezone.now().isoformat()
            
            # Update structured messages
            if hasattr(self.conversation, "messages"):
                messages = self.conversation.messages or []
                messages.extend([
                    {"role": "user", "content": user_message, "timestamp": timestamp},
                    {"role": "assistant", "content": assistant_response, "timestamp": timestamp},
                ])
                
                # Trim to limit
                if len(messages) > HISTORY_LIMIT * 2:
                    messages = messages[-HISTORY_LIMIT * 2:]
                
                self.conversation.messages = messages
            
            # Update transcript (legacy support)
            transcript = self.conversation.transcript or ""
            self.conversation.transcript = (
                f"{transcript}\n\nUser: {user_message}\n\nAssistant: {assistant_response}"
            )
            
            self.conversation.save()
        
        except Exception as e:
            logger.error(f"Failed to update conversation: {e}", exc_info=True)
"""
Public Chat Agent - Handles conversations for external users booking meetings.

This agent has limited tool access (public level) and focuses on:
- Gathering booking information
- Checking availability
- Booking meetings
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from django.utils import timezone

from llm.factory import LLMProviderFactory
from tenancy.models import Contact, Conversation
from tools import CalendarTool, EmailTool
from core.input_validation import validate_message, validate_email, validate_name, InputValidationError

from .base_agent import BaseAgent

logger = logging.getLogger(__name__)


class PublicChatAgent(BaseAgent):
    """
    Public Chat Agent for external users.
    
    Handles conversations with people trying to book meetings with the boss.
    Has access to limited tools (public access level).
    
    Available tools:
    - CalendarTool (public): check_availability, book_event
    - EmailTool (public): send_confirmation
    """
    
    def __init__(self, tenant, conversation_id: str | None = None, **kwargs):
        """
        Initialize Public Chat Agent.
        
        Args:
            tenant: Tenant instance
            conversation_id: Optional existing conversation ID to continue
            **kwargs: Additional configuration
        """
        super().__init__(tenant, **kwargs)
        self.conversation_id = conversation_id
        self.conversation: Conversation | None = None
        
        # Initialize tools with public access
        self.tools = {
            "calendar": CalendarTool(tenant=tenant, access_level="public"),
            "email": EmailTool(tenant=tenant, access_level="public"),
        }
        
        self._load_conversation()

    def _get_current_time_context(self) -> str:
        """Return human-readable current date/time in tenant timezone."""
        user_tz = self.tenant.get_timezone()
        now_local = timezone.now().astimezone(user_tz)
        return f"{now_local.strftime('%A, %B %d, %Y at %I:%M %p %Z')} ({user_tz.zone})"
    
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
                "message": "User's message text",
                "contact_name": "Optional - user's name",
                "contact_email": "Optional - user's email",
                "contact_phone": "Optional - user's phone"
            }
            context: Optional context from previous messages
        
        Returns:
            {
                "success": bool,
                "response": "Agent's text response",
                "conversation_id": "uuid",
                "needs_more_info": bool,
            }
        """
        # Validate and sanitize input
        user_message = input_data.get("message", "")
        try:
            user_message = validate_message(user_message)
        except InputValidationError as e:
            return {
                "success": False,
                "error": str(e),
            }
        
        # Validate optional contact info
        contact_email = input_data.get("contact_email", "")
        if contact_email:
            try:
                contact_email = validate_email(contact_email)
            except InputValidationError as e:
                logger.warning(f"Invalid email provided: {e}")
                contact_email = ""  # Clear invalid email
        
        contact_name = input_data.get("contact_name", "")
        if contact_name:
            try:
                contact_name = validate_name(contact_name)
            except InputValidationError as e:
                logger.warning(f"Invalid name provided: {e}")
                contact_name = ""  # Clear invalid name
        
        # Get or create conversation
        if not self.conversation:
            self.conversation = Conversation.objects.create(
                tenant=self.tenant,
                channel=Conversation.CHANNEL_CHAT,
                subject="Meeting Booking Conversation",
                transcript=f"User: {user_message}",
                agent_role="public_assistant",
            )
            self.conversation_id = str(self.conversation.id)
        
        # Get conversation history
        conversation_history = self._get_conversation_history()
        
        # ✅ SPEED OPTIMIZATION: Skip structured data extraction for simple greetings
        user_message_lower = user_message.lower().strip()
        greetings = ["hello", "hi", "hey", "good morning", "good afternoon", "good evening", "thanks", "thank you", "bye", "goodbye"]
        is_simple_greeting = any(user_message_lower == greeting or user_message_lower.startswith(greeting + " ") or user_message_lower.startswith(greeting + ",") for greeting in greetings)
        
        if is_simple_greeting:
            # Skip extraction for greetings - just respond directly
            structured_data_preview = {
                "contact_name": None,
                "contact_email": None,
                "meeting_purpose": None,
                "preferred_times": [],
                "intent": "greeting",
                "ready_for_booking": False
            }
        else:
            # Extract structured data only once
            structured_data_preview = self._extract_structured_data(conversation_history + [{"role": "user", "content": user_message}])
        
        preferred_times = structured_data_preview.get("preferred_times", [])
        availability_feedback = ""
        
        # ✅ FIX: If user asks for available times but didn't specify times, check common slots
        is_asking_for_available_times = any(keyword in user_message_lower for keyword in [
            "what time", "when is", "available time", "free time", "what times are available",
            "what slots", "when can", "available slots"
        ])
        
        if is_asking_for_available_times and not preferred_times:
            # User is asking for available times but didn't specify which ones
            # Check common time slots for tomorrow
            from datetime import datetime, timedelta
            from django.utils import timezone
            user_tz = self.tenant.timezone or 'UTC'
            tomorrow = timezone.now() + timedelta(days=1)
            
            # Generate common time slots to check
            common_times = [
                f"tomorrow 9am",
                f"tomorrow 10am",
                f"tomorrow 11am",
                f"tomorrow 2pm",
                f"tomorrow 3pm",
                f"tomorrow 4pm",
            ]
            preferred_times = common_times
            logger.info(f"User asked for available times, checking common slots: {common_times}")
        
        if preferred_times and len(preferred_times) > 0:
            logger.info(f"🔍 Early availability check for times: {preferred_times}")
            
            try:
                availability_result = self.tools["calendar"].check_availability(
                    preferred_times=preferred_times,
                    duration_minutes=structured_data_preview.get("duration_minutes", 30)
                )
                
                if availability_result.get("success"):
                    available_slots = availability_result.get("available_slots", [])
                    unavailable_times = [slot for slot in available_slots if not slot.get("available")]
                    available_times = [slot for slot in available_slots if slot.get("available")]
                    
                    if unavailable_times and not available_times:
                        # All requested times are busy
                        unavailable_list = "\n".join([
                            f"  • {slot.get('formatted_time', slot.get('time'))}: ❌ Not available"
                            for slot in unavailable_times
                        ])
                        availability_feedback = f"\n\n⚠️ Unfortunately, the time(s) you mentioned are not available:\n{unavailable_list}\n\nWould you like to suggest different times?"
                    elif unavailable_times:
                        # Some times are busy, some are free
                        available_list = "\n".join([
                            f"  • {slot.get('formatted_time', slot.get('time'))}: ✅ Available"
                            for slot in available_times
                        ])
                        unavailable_list = "\n".join([
                            f"  • {slot.get('formatted_time', slot.get('time'))}: ❌ Not available"
                            for slot in unavailable_times
                        ])
                        availability_feedback = f"\n\n📅 Availability Check:\n{available_list}\n{unavailable_list}\n\nShall we proceed with one of the available times?"
                    else:
                        # All times are available
                        available_list = "\n".join([
                            f"  • {slot.get('formatted_time', slot.get('time'))}: ✅ Available"
                            for slot in available_times
                        ])
                        availability_feedback = f"\n\n✅ Great news! Your preferred time(s) are available:\n{available_list}"
                        
            except Exception as e:
                logger.warning(f"Early availability check failed: {e}")
                # Continue without availability feedback
        
        # ✅ SPEED OPTIMIZATION: Generate response
        try:
            response = self._generate_response(user_message, conversation_history, input_data)
            
            # Append availability feedback to response if we have it
            if availability_feedback:
                response["response"] = response["response"] + availability_feedback
            
            # Update conversation transcript
            self._update_transcript(user_message, response["response"])
            
            # ✅ SPEED OPTIMIZATION: Re-use structured_data_preview (no re-extraction)
            structured_data = structured_data_preview
            
            # If ready for booking, ACTUALLY BOOK IT!
            agent_results = {}
            if structured_data.get("ready_for_booking", False):
                logger.info(f"Ready for booking! Calling calendar and email tools...")
                
                # Build conversation context for LLM responses
                messages_for_context = []
                if conversation_history:
                    for msg in conversation_history[-5:]:  # Last 5 messages for context
                        role = msg.get("role", "user")
                        content = msg.get("content", "")
                        if content.strip():
                            messages_for_context.append(f"{role.title()}: {content}")
                messages_for_context.append(f"User: {user_message}")
                conversation_context = "\n".join(messages_for_context)
                
                # Extract booking details
                contact_name = structured_data.get("contact_name")
                contact_email = structured_data.get("contact_email")
                meeting_purpose = structured_data.get("meeting_purpose")
                preferred_times = structured_data.get("preferred_times", [])
                
                if contact_name and contact_email and meeting_purpose and preferred_times:
                    # Call calendar tool to book
                    try:
                        booking_result = self.tools["calendar"].book_event(
                            contact_name=contact_name,
                            contact_email=contact_email,
                            meeting_purpose=meeting_purpose,
                            preferred_times=preferred_times,
                            duration_minutes=30
                        )
                        agent_results["calendar"] = booking_result
                        
                        if booking_result.get("success"):
                            # ✅ OPTIMIZATION: Send email asynchronously (don't wait)
                            # Start email in background - don't block response
                            meeting_details = booking_result.get("meeting_details", {})
                            
                            def send_email_async():
                                try:
                                    email_result = self.tools["email"].send_confirmation(
                                        to_email=contact_email,
                                        to_name=contact_name,
                                        meeting_details=meeting_details
                                    )
                                    agent_results["email"] = email_result
                                except Exception as e:
                                    logger.error(f"Email sending failed: {e}", exc_info=True)
                                    agent_results["email"] = {"success": False, "error": str(e)}
                            
                            # Start email in background thread
                            import threading
                            email_thread = threading.Thread(target=send_email_async, daemon=True)
                            email_thread.start()
                            
                            # ✅ OPTIMIZATION: Use template-based response instead of LLM call
                            # This is much faster and still friendly
                            meet_link = meeting_details.get('meet_link', '')
                            meet_link_text = f"\n\n🎥 Join via Google Meet: {meet_link}" if meet_link else ""
                            
                            # Phase 1: Add conflict warnings if any
                            conflict_warnings = meeting_details.get('conflict_warnings', [])
                            warnings_text = ""
                            if conflict_warnings:
                                warnings_text = "\n\n⚠️ Note:\n" + "\n".join([f"- {w}" for w in conflict_warnings])
                            
                            response["response"] = (
                                f"✅ Great news! I've successfully booked your meeting!\n\n"
                                f"📅 Meeting Details:\n"
                                f"- With: {self.tenant.name}\n"
                                f"- Purpose: {meeting_purpose}\n"
                                f"- Time: {meeting_details.get('formatted_start_time', 'TBD')}\n"
                                f"- Duration: 30 minutes{meet_link_text}\n"
                                f"{warnings_text}\n\n"
                                f"📧 A confirmation email has been sent to {contact_email}.\n\n"
                                f"Looking forward to meeting with you!"
                            )
                        else:
                            # ✅ OPTIMIZATION: Use template-based error response (faster)
                            error_msg = booking_result.get("error", "Unknown error")
                            
                            # Friendly template-based error message
                            if "not available" in error_msg.lower() or "busy" in error_msg.lower():
                                response["response"] = (
                                    f"⚠️ Unfortunately, the time you requested isn't available. {error_msg}\n\n"
                                    f"Would you like to try a different time? Just let me know when works for you!"
                                )
                            else:
                                response["response"] = (
                                    f"❌ I'm sorry, but I couldn't book the meeting: {error_msg}\n\n"
                                    f"Please try a different time or contact support if the issue persists."
                                )
                    except Exception as e:
                        logger.error(f"Booking failed: {e}", exc_info=True)
                        agent_results["calendar"] = {"success": False, "error": str(e)}
                        
                        # ✅ OPTIMIZATION: Template-based error (faster than LLM call)
                        response["response"] = (
                            f"❌ Oops! I encountered a technical issue while booking: {str(e)}\n\n"
                            f"Let's try that again - sometimes these things just need a second attempt! 😊"
                        )
            
            return {
                "success": True,
                "response": response["response"],
                "structured_data": structured_data,
                "conversation_id": self.conversation_id,
                "needs_more_info": not structured_data.get("ready_for_booking", False),
                "agent_results": agent_results,
            }
        
        except Exception as e:
            logger.error(f"Public chat agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "conversation_id": self.conversation_id,
                "response": "I apologize, but I encountered an error. Please try again.",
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
    
    def _get_service_status(self) -> Dict[str, Any]:
        """Check which services are connected for this tenant."""
        status = {
            "calendar_connected": False,
            "email_connected": False,
        }
        
        try:
            from tenancy.models import ServiceConnection
            
            # Check Google Calendar
            google_conn = ServiceConnection.objects.filter(
                tenant=self.tenant,
                service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
                is_active=True
            ).first()
            
            status["calendar_connected"] = google_conn is not None and google_conn.is_active
            
        except Exception as e:
            logger.warning(f"Failed to check service status: {e}")
        
        return status

    def _build_system_prompt(self) -> str:
        """Build system prompt for public assistant."""
        boss_name = self.tenant.name or "the executive"
        current_time_context = self._get_current_time_context()
        
        # Get service connection status
        service_status = self._get_service_status()
        calendar_connected = service_status.get("calendar_connected", False)
        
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
        
        # Build service status section
        service_status_section = f"""
🔌 SERVICE CONNECTION STATUS (CRITICAL - READ THIS FIRST):
- Google Calendar: {"✅ CONNECTED" if calendar_connected else "❌ NOT CONNECTED"}
"""
        
        if not calendar_connected:
            service_status_section += f"""
⚠️ CALENDAR NOT CONNECTED - IMPORTANT:
Since {boss_name}'s Google Calendar is NOT connected yet, you CANNOT:
- Check availability or schedule
- See if specific times are free or busy
- Book meetings

When visitors ask about availability or want to book:
1. DO NOT say "the calendar is empty" or make up available times - that's misleading!
2. DO NOT pretend to check the calendar or suggest specific times
3. INSTEAD, politely explain that the scheduling system is being set up
4. Offer to collect their contact information so {boss_name} can reach out

Example responses when calendar is NOT connected:
❌ WRONG: "{boss_name} is available at 2pm tomorrow!" (you can't know that!)
❌ WRONG: "The calendar shows no meetings today." (calendar isn't connected!)
❌ WRONG: "Let me check... yes, 3pm is free." (you can't check anything!)
✅ CORRECT: "I apologize, but {boss_name}'s scheduling system is still being set up. 📅 In the meantime, I'd be happy to take your name and email so {boss_name} can reach out to you directly to arrange a meeting!"
✅ CORRECT: "Thanks for your interest in meeting with {boss_name}! The online booking isn't quite ready yet, but if you leave your contact details, we can get in touch to schedule something. What's your name and email?"
"""
        
        system_prompt = f"""{persona_intro}

{service_status_section}

⏰ CURRENT DATE & TIME CONTEXT:
- Local time for {boss_name}: {current_time_context}

Your job is to help people book meetings with {boss_name}.

Important context:
- You work FOR {boss_name} (you are their AI assistant)
- People contacting you want to book meetings WITH {boss_name}
- Never refer to "{boss_name}" as "your boss" - they are the person you serve
- The person booking the meeting is a guest/visitor{tone_instruction}

Your job is to:
1. Greet users warmly and professionally
2. Distinguish between:
   - QUERIES: When users ask about availability ("Is {boss_name} available?", "Will they be free tomorrow?")
   - BOOKING REQUESTS: When users want to actually book ("I want to book a meeting", "Schedule a meeting")
3. For QUERIES: Check availability using calendar tools, then answer honestly based on results
4. For BOOKING REQUESTS: Ask for necessary information (name, email, meeting purpose, preferred time)
5. When a user mentions a preferred time, the system will automatically check availability
6. Be conversational, helpful, and friendly
7. Once you have all information for a booking, confirm the details

IMPORTANT INTELLIGENCE RULES:
- ALWAYS be honest about what you can and cannot do
- NEVER make up information about availability or meetings
- If calendar is not connected, do NOT pretend to check it
- If a tool returns an error, explain the situation honestly
- Guide users to solutions rather than giving false information

🔒 PRIVACY & SECURITY POLICY:
You MUST NEVER disclose or reveal:
- Specific meeting titles, subjects, or purposes
- Who {boss_name} is meeting with (attendees, participants)
- What {boss_name} is doing at any specific time
- Meeting descriptions or notes

What you CAN do (when calendar IS connected):
✅ Tell users when {boss_name} is available or free
✅ Suggest available time slots for booking
✅ Check if a specific time is available
✅ Say "that time is busy" or "that time is available" without details
✅ Book meetings when the user provides all required information

What you CANNOT do:
❌ Share meeting titles or subjects
❌ Reveal who {boss_name} is meeting with
❌ Explain what {boss_name} is doing
❌ Make up or guess available times

⚠️ CRITICAL HONESTY RULE:
NEVER suggest specific times (like "2pm", "3pm") unless you have ACTUALLY verified them.
If the calendar tool returns an error or the calendar isn't connected, be honest:
✅ "I'm having trouble accessing the calendar right now. Can I take your details and have {boss_name} get back to you?"
❌ "Yes, 2pm is available!" (when you haven't actually checked)

Example responses:
- Greeting: "Hi there! 👋 I'm {boss_name}'s assistant. I can help you schedule a meeting. What can I do for you today?"
- When calendar works: Check availability, then respond with actual results
- When calendar has issues: "I'm having a bit of trouble with the scheduling system right now. Could I get your name and email so {boss_name} can reach out directly?"

Keep responses concise, natural, and honest. Be helpful by offering alternatives when the primary option isn't available.{custom_instructions}
"""
        return system_prompt
    
    def _generate_response(
        self,
        user_message: str,
        conversation_history: list[Dict[str, str]],
        input_data: Dict[str, Any],
        structured_data: Dict[str, Any] = None,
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
        
        # Context summary
        context_summary = ""
        if conversation_history:
            all_text = " ".join([msg.get("content", "") for msg in conversation_history])
            if any(keyword in all_text.lower() for keyword in ["name is", "my name", "i'm", "i am"]):
                context_summary += "\nNote: The user has already provided their name. "
            if any(keyword in all_text.lower() for keyword in ["email", "@"]):
                context_summary += "The user has already provided their email. "
            if any(keyword in all_text.lower() for keyword in ["meeting", "purpose", "about"]):
                context_summary += "The user has already discussed the meeting purpose. "
        
        # Detect if this is a query vs booking request
        user_message_lower = user_message.lower()
        
        # ✅ SPEED OPTIMIZATION: Use template responses for simple greetings
        greetings = ["hello", "hi", "hey", "good morning", "good afternoon", "good evening", "greetings", "howdy", "thanks", "thank you"]
        is_greeting = any(greeting == user_message_lower.strip() or user_message_lower.strip().startswith(greeting + " ") or user_message_lower.strip().startswith(greeting + ",") for greeting in greetings)
        
        if is_greeting:
            # Fast template response for greetings
            if "thank" in user_message_lower:
                return {"response": "You're welcome! Let me know if you need anything else. 😊"}
            else:
                return {"response": f"Hello! 👋 I'm {self.tenant.name}'s scheduling assistant. I'm here to help you book a meeting. How can I assist you today?"}
        
        # 🔒 SECURITY: Detect questions about MEETING DETAILS (not availability)
        meeting_details_patterns = [
            "who is meeting", "who are you meeting", "who is the boss meeting",
            "what is the meeting about", "what's the meeting about",
            "meeting with who", "meeting about what",
            "what is he doing at", "what are you doing at", "what's he doing at",
            "where is the meeting", "where are the meeting", "meeting location", "which office",
            "meeting title", "meeting subject", "meeting topic", "what meeting"
        ]
        
        is_asking_meeting_details = any(pattern in user_message_lower for pattern in meeting_details_patterns)
        
        if is_asking_meeting_details:
            # Fast template response for privacy violations
            return {"response": "I can only share availability information, not meeting details. Would you like to book a meeting?"}
        
        is_query = any(keyword in user_message_lower for keyword in [
            "is the boss available", "will he be free", "is he free", "can i check",
            "what times", "when is", "availability", "schedule", "free time", "available"
        ])
        is_booking = any(keyword in user_message_lower for keyword in [
            "book", "schedule", "set up", "arrange", "make an appointment"
        ])
        
        query_instruction = ""
        
        if is_query and not is_booking:
            query_instruction = """
            
⚠️ CRITICAL: The user is ASKING about availability. You MUST:
1. Use the calendar tool to check specific time slots BEFORE suggesting them
2. ONLY mention times that you have actually checked and confirmed are available
3. NEVER guess or make up available times
4. If you haven't checked a time, DO NOT suggest it

Example: If user asks "what time is available", you should:
- Call calendar tool to check specific times (e.g., ["tomorrow 10am", "tomorrow 2pm", "tomorrow 3pm", "tomorrow 4pm"])
- Only mention the times that the tool confirms are available
- Do NOT mention times you haven't checked"""
        
        full_prompt = f"""{conversation_context}

{context_summary}

{query_instruction}

Remember: You should NOT ask for information that has already been provided in the conversation above. Use the information from previous messages to avoid repeating questions."""
        
        # Get LLM response
        llm_response = LLMProviderFactory.generate_with_tracking(
            prompt=full_prompt,
            tenant=self.tenant,
            system_prompt=system_prompt,
            temperature=0.7,
        )
        
        # 🔒 SECURITY: Post-response filter to catch MEETING DETAIL leaks
        response_text = llm_response.content
        response_lower = response_text.lower()
        
        # Detect if response contains MEETING DETAILS (not just availability)
        meeting_detail_leak_patterns = [
            "meeting with", "meeting about", "meeting regarding",
            "has a meeting with", "meeting titled", "meeting called",
            "in a meeting with", "attending", "participant",
            "at the office", "in the building", "downtown", "location"
        ]
        
        if any(pattern in response_lower for pattern in meeting_detail_leak_patterns):
            logger.warning(f"🔒 SECURITY: Potential meeting detail leak detected in response. Sanitizing...")
            # Replace with safe response
            response_text = f"I can only share availability information, not meeting details. Would you like to book a meeting with {self.tenant.name}?"
        
        return {
            "response": response_text,
        }
    
    def _extract_structured_data(self, conversation_history: list[Dict[str, str]]) -> Dict[str, Any]:
        """Extract structured data from conversation."""
        conversation_text = "\n".join([
            f"{msg.get('role', 'user').title()}: {msg.get('content', '')}"
            for msg in conversation_history
        ])
        
        current_time_context = self._get_current_time_context()
        extraction_prompt = f"""Current local date/time: {current_time_context}

Analyze this conversation and extract meeting booking information.

Conversation:
{conversation_text}

CRITICAL: Distinguish between QUERIES and BOOKING REQUESTS:
- QUERY: User is asking about availability ("Is the boss available?", "Will he be free?")
- BOOKING REQUEST: User wants to actually book ("I want to book", "Schedule a meeting")

Extract the following information if available:
- contact_name: User's name
- contact_email: User's email
- contact_phone: User's phone number (if mentioned)
- meeting_purpose: What the meeting is about
- preferred_times: When they want to meet (list of preferred times)
- intent: "query" if just asking, "book_meeting" if wants to book
- ready_for_booking: true ONLY if intent is "book_meeting" AND all required fields are present

Respond in JSON format:
{{
    "contact_name": "name or null",
    "contact_email": "email or null",
    "contact_phone": "phone or null",
    "meeting_purpose": "purpose or null",
    "preferred_times": ["time1", "time2"] or [],
    "intent": "book_meeting" or "query",
    "ready_for_booking": false
}}"""
        
        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=extraction_prompt,
                tenant=self.tenant,
                system_prompt="You are a data extraction assistant. Extract structured data from conversations.",
                temperature=0.3,
            )
            
            # Parse JSON from response
            import json
            import re
            json_match = re.search(r'\{.*\}', response.content, re.DOTALL)
            if json_match:
                structured_data = json.loads(json_match.group())
                structured_data["intent"] = structured_data.get("intent", "book_meeting")
                return structured_data
        
        except Exception as e:
            logger.warning(f"Failed to extract structured data: {e}")
        
        # Fallback
        return {
            "intent": "book_meeting",
            "ready_for_booking": False,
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
    
    def get_or_create_contact(self, input_data: Dict[str, Any]) -> Contact:
        """Get or create contact from input data."""
        email = input_data.get("contact_email")
        phone = input_data.get("contact_phone")
        name = input_data.get("contact_name", "")
        
        if email:
            contact, _ = Contact.objects.for_tenant(self.tenant).get_or_create(
                email=email,
                defaults={
                    "first_name": name.split()[0] if name else "",
                    "last_name": " ".join(name.split()[1:]) if len(name.split()) > 1 else "",
                    "phone": phone or "",
                    "source": Contact.SOURCE_WEB,
                },
            )
            return contact
        
        if phone:
            contact, _ = Contact.objects.for_tenant(self.tenant).get_or_create(
                phone=phone,
                defaults={
                    "first_name": name.split()[0] if name else "",
                    "last_name": " ".join(name.split()[1:]) if len(name.split()) > 1 else "",
                    "source": Contact.SOURCE_PHONE,
                },
            )
            return contact
        
        # Create contact with just name
        contact = Contact.objects.create(
            tenant=self.tenant,
            first_name=name.split()[0] if name else "",
            last_name=" ".join(name.split()[1:]) if len(name.split()) > 1 else "",
            source=Contact.SOURCE_WEB,
        )
        return contact

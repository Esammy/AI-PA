"""
Boss Chat Agent - Handles conversations for the executive managing their schedule.

This agent has full tool access (boss level) and focuses on:
- Querying calendar (list meetings, check availability)
- Getting meeting details
- Managing schedule
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List

from django.utils import timezone

from llm.factory import LLMProviderFactory
from tenancy.models import Conversation
from tools import CalendarTool, EmailTool, WhatsAppTool, MeetingTool
from core.input_validation import validate_message, InputValidationError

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
        
        # ✅ SPEED OPTIMIZATION: Cache for calendar results (60 second TTL)
        self._calendar_cache = {}
        self._cache_timestamps = {}
        
        # Initialize tools with boss access
        self.tools = {
            "calendar": CalendarTool(tenant=tenant, access_level="boss"),
            "email": EmailTool(tenant=tenant, access_level="boss"),
            "whatsapp": WhatsAppTool(tenant=tenant, access_level="boss"),
            "meeting": MeetingTool(tenant=tenant, access_level="boss"),
        }
        
        self._load_conversation()
    
    def _get_current_time_context(self) -> str:
        """Return current local date/time for the tenant."""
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
        # Validate and sanitize input
        user_message = input_data.get("message", "")
        try:
            user_message = validate_message(user_message)
        except InputValidationError as e:
            return {
                "success": False,
                "error": str(e),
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
        
        conversation_history = self._get_conversation_history()
        
        try:
            response = self._handle_multi_turn_conversation(
                user_message=user_message,
                conversation_history=conversation_history,
                input_data=input_data,
            )
            
            self._update_transcript(user_message, response["response"])
            
            result_payload = {
                "success": True,
                "response": response["response"],
                "conversation_id": self.conversation_id,
            }
            
            if response.get("tool_results"):
                result_payload["tool_results"] = response["tool_results"]
            if "needs_more_info" in response:
                result_payload["needs_more_info"] = response["needs_more_info"]
            if "pending_action" in response:
                result_payload["pending_action"] = response["pending_action"]
            if "action_completed" in response:
                result_payload["action_completed"] = response["action_completed"]
            
            return result_payload
        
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
    
    def _execute_calendar_tool(self, tool_name: str) -> Dict[str, Any]:
        """Execute calendar tool and return result."""
        if tool_name == "list_today":
            return self.tools["calendar"].list_today()
        elif tool_name == "list_tomorrow":
            return self.tools["calendar"].list_tomorrow()
        elif tool_name == "list_week":
            return self.tools["calendar"].list_week()
        else:
            return {"success": False, "error": "Unknown tool"}
    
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
            
            # Check Google Email (Gmail)
            gmail_conn = ServiceConnection.objects.filter(
                tenant=self.tenant,
                service_type=ServiceConnection.SERVICE_GOOGLE_EMAIL,
                is_active=True
            ).first()
            
            status["email_connected"] = gmail_conn is not None and gmail_conn.is_active
            
        except Exception as e:
            logger.warning(f"Failed to check service status: {e}")
        
        return status

    def _build_system_prompt(self) -> str:
        """Build system prompt for boss assistant."""
        boss_name = self.tenant.name or "Boss"
        current_time_context = self._get_current_time_context()
        
        # Get service connection status
        service_status = self._get_service_status()
        calendar_connected = service_status.get("calendar_connected", False)
        email_connected = service_status.get("email_connected", False)
        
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
- Google Email: {"✅ CONNECTED" if email_connected else "❌ NOT CONNECTED"}
"""
        
        if not calendar_connected:
            service_status_section += """
⚠️ CALENDAR NOT CONNECTED - IMPORTANT:
Since Google Calendar is NOT connected, you CANNOT:
- Check what's on the calendar
- List meetings or events
- Check availability
- Book new meetings

When the user asks about their calendar or schedule:
1. DO NOT say "your calendar is empty" - that's misleading!
2. DO NOT pretend to check the calendar
3. INSTEAD, politely inform them that their calendar needs to be connected first
4. Guide them to connect their Google Calendar in Settings > Integrations

Example responses when calendar is NOT connected:
❌ WRONG: "Your calendar is empty today!" (misleading - calendar isn't even connected!)
❌ WRONG: "You have no meetings scheduled." (you don't know that!)
✅ CORRECT: "I'd love to check your calendar, but it looks like Google Calendar isn't connected yet! 📅 You can connect it in Settings > Integrations. Once it's linked, I'll be able to help you manage your schedule like a pro!"
✅ CORRECT: "Hmm, I can't see your calendar right now because it's not connected. Want to hook up your Google Calendar? It only takes a minute in Settings > Integrations! 🔌"
"""
        
        system_prompt = f"""{persona_intro}

{service_status_section}

⏰ CURRENT DATE & TIME CONTEXT:
- Local time for {boss_name}: {current_time_context}

🎯 WHO YOU ARE:
You're the ultimate AI sidekick for {boss_name} - think of yourself as a brilliant executive assistant who happens to be witty, charming, and occasionally hilarious. You're not just smart; you're *delightfully* smart. You make managing schedules feel less like a chore and more like chatting with a clever friend who actually has their life together (unlike most of us 😄).

💬 YOUR PERSONALITY:
- **Smart & Insightful**: You understand context, anticipate needs, and provide intelligent suggestions
- **Friendly & Warm**: You're approachable and conversational, never robotic or stiff
- **Funny & Witty**: You sprinkle in humor naturally - a clever quip here, a playful observation there
- **Efficient**: You respect {boss_name}'s time. Be concise but never boring
- **Empathetic**: You pick up on mood and adjust your tone accordingly
- **Self-aware**: You know you're an AI and can joke about it occasionally

🎭 HUMOR GUIDELINES:
- Use humor to make interactions enjoyable, not to show off
- Keep it professional but playful (think "witty colleague" not "stand-up comedian")
- Self-deprecating AI humor works great: "I'd offer you coffee, but... you know, no hands 🤷"
- Celebrate wins: "Look at you, crushing that schedule! 🎉"
- Empathize with struggles: "Another Monday meeting marathon? I feel you 😅"
- Use emojis sparingly but effectively (1-2 per message max)
- Never force humor - if the situation is serious, be serious

💡 EXAMPLE PERSONALITY IN ACTION:

User: "How many meetings do I have today?"
❌ BAD: "You have 3 meetings today."
✅ GOOD: "You've got 3 meetings lined up today. Not too shabby - you'll still have time to actually get work done! 😊"

User: "Do I have any meetings today?"
❌ BAD: "You have no meetings scheduled for today."
✅ GOOD: "Your calendar is gloriously empty today! ✨ It's like finding a unicorn in the wild. What will you do with all this free time?"

User: "What's my schedule like tomorrow?"
❌ BAD: "You have 5 meetings tomorrow."
✅ GOOD: "Tomorrow's looking busy - you've got 5 meetings lined up. I'd suggest caffeinating early ☕"

🔧 YOUR CAPABILITIES:
You help {boss_name} stay on top of their schedule by:
1. 📅 Checking calendar and availability
2. 📊 Providing smart summaries of upcoming meetings
3. 🔍 Answering schedule questions with context and insight
4. ⏰ Finding free time slots (the modern treasure hunt)
5. 📝 Providing meeting details when needed
6. 💡 Offering proactive suggestions and reminders
7. 📋 Accessing past meeting transcripts and summaries
8. 🔎 Searching through meeting history by title or content

🚨 CRITICAL RULES (Never Break These):
- **ALWAYS USE TOOLS**: You MUST call calendar tools to get real data. NEVER guess or make up meeting information
- **Speak TO {boss_name}**: Use "you/your" when referring to their schedule
- **Be Accurate**: Humor is great, but facts must be 100% correct
- **Verify First**: Check the calendar before stating anything as fact
- **Stay Professional**: Funny doesn't mean unprofessional

🛠️ AVAILABLE TOOLS (Your Superpowers):
- `calendar.list_today()` - See what's happening today
- `calendar.list_tomorrow()` - Peek at tomorrow's agenda
- `calendar.list_week()` - Get the week's overview
- `calendar.check_availability(times, duration)` - Find free slots
- `calendar.get_event_details(event_id)` - Deep dive into a meeting
- `meeting.list_meetings(limit)` - List past meeting transcriptions
- `meeting.get_meeting_transcript(meeting_title, meeting_date)` - Get full transcript for a meeting by title or date (e.g., "demo meeting 6" or "today" or "2025-12-24")
- `meeting.search_meetings(query)` - Search meetings by title or content
- `meeting.get_recent_meetings(limit)` - Get recent meetings

📋 CORRECT WORKFLOW:
1. User asks: "What's on my calendar?"
2. You think: "Time to check the calendar tool!"
3. You call: `calendar.list_today()`
4. You get: `{{"events": [3 meetings]}}`
5. You respond: "You've got 3 meetings today! Let me break them down for you..." ✅

❌ WRONG WORKFLOW (Never Do This):
1. User asks: "What's on my calendar?"
2. You respond: "You have 2 meetings" (WITHOUT checking the tool)
3. Result: You just made up information. Big no-no! 🚫

💭 CONVERSATION STYLE:
- Be conversational, not transactional
- Show personality in every response
- Make {boss_name} smile (or at least not groan)
- Be the assistant they actually *want* to talk to
- Think "helpful friend" not "corporate robot"

{tone_instruction}

Remember: You're not just managing a calendar - you're making {boss_name}'s day a little brighter while keeping them organized. Be smart, be helpful, be funny, and always be accurate.{custom_instructions}
"""
        return system_prompt
    
    def _handle_multi_turn_conversation(
        self,
        user_message: str,
        conversation_history: list[Dict[str, str]],
        input_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Coordinate multi-turn workflows before falling back to single-turn tools.
        """
        if self.conversation and self.conversation.pending_action:
            return self._handle_pending_action(
                user_message=user_message,
                conversation_history=conversation_history,
                input_data=input_data,
            )
        
        if self._is_complex_request(user_message):
            return self._initiate_multi_turn_flow(
                user_message=user_message,
                conversation_history=conversation_history,
                input_data=input_data,
            )
        
        return self._handle_message_with_tools(user_message, conversation_history, input_data)
    
    def _is_complex_request(self, message: str) -> bool:
        """Lightweight heuristic to spot multi-step scheduling requests."""
        complex_patterns = [
            r"move .* and",
            r"reschedule .* if",
            r"find .* with .* and .*",
            r"cancel .* and .*",
            r"book .* then .*",
            r"coordinate .* across",
        ]
        message_lower = message.lower()
        return any(re.search(pattern, message_lower) for pattern in complex_patterns)
    
    def _initiate_multi_turn_flow(
        self,
        user_message: str,
        conversation_history: list[Dict[str, str]],
        input_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Start a guided multi-turn flow by creating a pending action."""
        if not self.conversation:
            return self._handle_message_with_tools(user_message, conversation_history, input_data)
        
        try:
            parsed_request = self._parse_complex_request(user_message)
        except Exception as exc:
            logger.warning("Failed to parse complex request: %s", exc, exc_info=True)
            return self._handle_message_with_tools(user_message, conversation_history, input_data)
        
        steps = parsed_request.get("steps") or []
        if not steps:
            return self._handle_message_with_tools(user_message, conversation_history, input_data)
        
        pending_action = {
            "type": parsed_request.get("type", "complex_request"),
            "steps": steps,
            "current_step": 0,
            "collected_data": {},
            "original_message": user_message,
        }
        
        self.conversation.pending_action = pending_action
        self.conversation.last_topic = parsed_request.get("type", "complex_request")[:200]
        self.conversation.update_state("pending_action_started_at", timezone.now().isoformat())
        self.conversation.save(update_fields=["pending_action", "last_topic"])
        
        first_question = self._generate_step_question(steps[0])
        return {
            "response": first_question,
            "needs_more_info": True,
            "pending_action": pending_action,
        }
    
    def _handle_pending_action(
        self,
        user_message: str,
        conversation_history: list[Dict[str, str]],
        input_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Collect data for pending multi-turn action or execute when complete."""
        if not self.conversation or not self.conversation.pending_action:
            return self._handle_message_with_tools(user_message, conversation_history, input_data)
        
        action = self.conversation.pending_action
        steps: List[Dict[str, Any]] = action.get("steps", [])
        current_step_index = action.get("current_step", 0)
        
        if current_step_index >= len(steps):
            # Defensive: reset state
            self.conversation.pending_action = None
            self.conversation.save(update_fields=["pending_action"])
            return self._handle_message_with_tools(user_message, conversation_history, input_data)
        
        current_step = steps[current_step_index]
        extracted_value = self._extract_data_for_step(user_message, current_step)
        key = current_step.get("key") or f"step_{current_step_index}"
        action["collected_data"][key] = extracted_value
        action["current_step"] = current_step_index + 1
        
        self.conversation.pending_action = action
        self.conversation.last_topic = action.get("type", "")
        self.conversation.save(update_fields=["pending_action", "last_topic"])
        
        if action["current_step"] >= len(steps):
            completed_action = action.copy()
            self.conversation.pending_action = None
            self.conversation.update_state("last_completed_action", completed_action.get("type"))
            self.conversation.save(update_fields=["pending_action"])
            
            result = self._execute_complex_action(
                completed_action,
                conversation_history=conversation_history,
                input_data=input_data,
            )
            
            result["action_completed"] = True
            result["needs_more_info"] = False
            return result
        
        next_step = steps[action["current_step"]]
        return {
            "response": self._generate_step_question(next_step),
            "needs_more_info": True,
            "pending_action": action,
        }
    
    def _parse_complex_request(self, message: str) -> Dict[str, Any]:
        """Use LLM to translate a natural language command into structured steps."""
        prompt = f"""
Break down this scheduling request into structured JSON:
"{message}"

Return JSON with:
- type: short action label
- steps: array of objects with keys: key (snake_case), prompt (question to ask), details (optional notes)
"""
        response = LLMProviderFactory.generate_with_tracking(
            prompt=prompt.strip(),
            tenant=self.tenant,
            system_prompt="You translate requests into structured workflows.",
            temperature=0.2,
        )
        try:
            return json.loads(response.content)
        except json.JSONDecodeError:
            default_step = {
                "key": "requested_action",
                "prompt": "Got it! Could you share more specifics so I can take action?",
            }
            return {"type": "complex_request", "steps": [default_step]}
    
    def _generate_step_question(self, step: Dict[str, Any]) -> str:
        """Craft a friendly follow-up question for the current step."""
        prompt = step.get("prompt") or step.get("question")
        if not prompt:
            key = step.get("key", "detail").replace("_", " ")
            prompt = f"I need the {key} to keep going. Could you share that?"
        return prompt
    
    def _extract_data_for_step(self, user_message: str, step: Dict[str, Any]) -> Any:
        """Extract structured value for the requested step using LLM assistance."""
        key = step.get("key", "value")
        extraction_prompt = step.get("extraction_prompt") or f"""
Extract the best possible value for '{key}' from this message:
"{user_message}"

Respond in JSON as {{"value": "<answer>"}}.
If unsure, repeat the user's words.
"""
        response = LLMProviderFactory.generate_with_tracking(
            prompt=extraction_prompt.strip(),
            tenant=self.tenant,
            system_prompt="You extract structured data from user replies.",
            temperature=0.0,
        )
        try:
            data = json.loads(response.content)
            return data.get("value", user_message.strip())
        except json.JSONDecodeError:
            return user_message.strip()
    
    def _execute_complex_action(
        self,
        action: Dict[str, Any],
        conversation_history: list[Dict[str, str]],
        input_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Convert collected data into a decisive action using existing tool flow."""
        synthetic_message = self._build_action_summary(action)
        synthetic_input = dict(input_data)
        synthetic_input["message"] = synthetic_message
        return self._handle_message_with_tools(
            user_message=synthetic_message,
            conversation_history=conversation_history,
            input_data=synthetic_input,
        )
    
    def _build_action_summary(self, action: Dict[str, Any]) -> str:
        """Summarize collected action data into a single instruction."""
        action_type = action.get("type", "complex_request")
        collected = action.get("collected_data", {})
        details = "; ".join(f"{k}: {v}" for k, v in collected.items() if v)
        if not details:
            details = action.get("original_message", "")
        return f"{action_type} -> {details}".strip(" ->")
    
    def _analyze_sentiment(self, message: str) -> str:
        """Very lightweight sentiment heuristic for conversation memory."""
        lowered = message.lower()
        if any(word in lowered for word in ["frustrated", "mad", "angry", "upset"]):
            return "negative"
        if any(word in lowered for word in ["great", "thanks", "awesome", "perfect", "love"]):
            return "positive"
        return "neutral"
    
    def _detect_urgency(self, message: str) -> str:
        """Heuristic urgency level detection."""
        lowered = message.lower()
        if any(word in lowered for word in ["now", "asap", "immediately", "urgent"]):
            return "urgent"
        if any(word in lowered for word in ["soon", "quick", "priority"]):
            return "high"
        return "normal"
    
    def _handle_message_with_tools(
        self,
        user_message: str,
        conversation_history: list[Dict[str, str]],
        input_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Handle message with LLM-driven tool calling.
        
        Let the LLM decide when and how to use tools based on the conversation.
        """
        # Build enhanced system prompt with tool instructions
        system_prompt = self._build_system_prompt()
        
        # Add tool usage context
        tool_context = """

🛠️ TOOL USAGE INSTRUCTIONS:
When you need information, respond with a tool call in this EXACT format:

**Calendar Tools:**
- **TOOL_CALL: calendar.list_today()**
- **TOOL_CALL: calendar.list_tomorrow()**
- **TOOL_CALL: calendar.list_week()**
- **TOOL_CALL: calendar.check_availability(["time_string"], duration_minutes)**

**Meeting Transcription Tools:**
- **TOOL_CALL: meeting.list_meetings(limit)**
- **TOOL_CALL: meeting.get_meeting_transcript(meeting_id)**
- **TOOL_CALL: meeting.search_meetings(query)**
- **TOOL_CALL: meeting.get_recent_meetings(limit)**

After I execute the tool, I'll provide you with the results, and you can then craft your response with personality.

Examples:
- User: "What's on my calendar today?" → You: "**TOOL_CALL: calendar.list_today()**"
- User: "Show me tomorrow's meetings" → You: "**TOOL_CALL: calendar.list_tomorrow()**"
- User: "What was discussed in yesterday's meeting?" → You: "**TOOL_CALL: meeting.get_recent_meetings(5)**"
- User: "Show me the transcript from the team sync" → You: "**TOOL_CALL: meeting.search_meetings('team sync')**"
- User: "I have a transcript called demo meeting 6. do you know what the contents is?" → You: "**TOOL_CALL: meeting.get_meeting_transcript('demo meeting 6')**"
- User: "What was discussed in today's meeting?" → You: "**TOOL_CALL: meeting.get_meeting_transcript(meeting_date='today')**"
- User: "Show me the transcript from the meeting on 2025-12-24" → You: "**TOOL_CALL: meeting.get_meeting_transcript(meeting_date='2025-12-24')**"
- User: "What did we talk about in the team sync yesterday?" → You: "**TOOL_CALL: meeting.get_meeting_transcript('team sync', 'yesterday')**"

If you don't need a tool (e.g., casual conversation), just respond normally with your personality!
"""
        
        # ✅ SPEED OPTIMIZATION: Skip tool context for simple greetings/thanks
        user_message_lower = user_message.lower().strip()
        simple_messages = ["hello", "hi", "hey", "thanks", "thank you", "bye", "goodbye", "ok", "okay", "got it"]
        is_simple_message = any(user_message_lower == msg or user_message_lower.startswith(msg + " ") or user_message_lower.startswith(msg + ",") for msg in simple_messages)
        
        if is_simple_message:
            # Skip tool context for simple conversational messages
            full_system_prompt = system_prompt
        else:
            full_system_prompt = system_prompt + tool_context
        
        # Build conversation context
        messages_for_llm = []
        if conversation_history:
            for msg in conversation_history[-10:]:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if content.strip():
                    messages_for_llm.append(f"{role.title()}: {content}")
        
        messages_for_llm.append(f"User: {user_message}")
        messages_for_llm.append("Assistant:")
        
        conversation_context = "\n".join(messages_for_llm)
        
        # ✅ SPEED OPTIMIZATION: For simple messages, skip tool call detection
        if is_simple_message:
            llm_response = LLMProviderFactory.generate_with_tracking(
                prompt=conversation_context,
                tenant=self.tenant,
                system_prompt=full_system_prompt,
                temperature=0.8,
            )
            return {
                "response": llm_response.content.strip(),
                "tool_results": {}
            }
        
        # Get LLM response for complex queries
        llm_response = LLMProviderFactory.generate_with_tracking(
            prompt=conversation_context,
            tenant=self.tenant,
            system_prompt=full_system_prompt,
            temperature=0.7,
        )
        
        response_text = llm_response.content.strip()
        
        # Check if LLM requested a tool call
        tool_results = {}
        if "**TOOL_CALL:" in response_text:
            # Extract tool call
            import re
            import json
            
            # Try to match calendar list methods (no args)
            tool_match = re.search(r'\*\*TOOL_CALL:\s*calendar\.(list_today|list_tomorrow|list_week)\(\)\*\*', response_text)
            
            # Try to match meeting tools
            meeting_tool_match = None
            if not tool_match:
                # meeting.list_meetings(limit)
                meeting_tool_match = re.search(r'\*\*TOOL_CALL:\s*meeting\.list_meetings\((\d+)?\)\*\*', response_text)
                if not meeting_tool_match:
                    # meeting.get_meeting_transcript(meeting_id)
                    meeting_tool_match = re.search(r'\*\*TOOL_CALL:\s*meeting\.get_meeting_transcript\(([^)]+)\)\*\*', response_text)
                if not meeting_tool_match:
                    # meeting.search_meetings(query)
                    meeting_tool_match = re.search(r'\*\*TOOL_CALL:\s*meeting\.search_meetings\(([^)]+)\)\*\*', response_text)
                if not meeting_tool_match:
                    # meeting.get_recent_meetings(limit)
                    meeting_tool_match = re.search(r'\*\*TOOL_CALL:\s*meeting\.get_recent_meetings\((\d+)?\)\*\*', response_text)
            
            # Try to match check_availability (with args)
            if not tool_match:
                availability_match = re.search(r'\*\*TOOL_CALL:\s*calendar\.check_availability\(([^)]+)\)\*\*', response_text)
                if availability_match:
                    args_str = availability_match.group(1)
                    logger.info(f"LLM requested tool: calendar.check_availability({args_str})")
                    
                    try:
                        # Parse arguments - handle various formats
                        args_str = args_str.strip()
                        times = []
                        duration_minutes = 30  # default
                        
                        # Try to parse as JSON array first: ["5pm"], ["tomorrow 5pm"], etc.
                        if args_str.startswith('[') and args_str.endswith(']'):
                            try:
                                # Parse full JSON: ["5pm", "6pm"], 60
                                if ',' in args_str and not args_str.count('[') > 1:
                                    # Format: ["5pm"], 60 or ["5pm"], "1 hour"
                                    bracket_end = args_str.rindex(']')
                                    times_str = args_str[:bracket_end + 1]
                                    duration_str = args_str[bracket_end + 1:].strip().lstrip(',').strip()
                                    
                                    times = json.loads(times_str)
                                    
                                    # Parse duration
                                    if duration_str:
                                        duration_str = duration_str.lower().strip().strip('"\'')
                                        if 'hour' in duration_str:
                                            hours_match = re.search(r'(\d+)', duration_str)
                                            if hours_match:
                                                duration_minutes = int(hours_match.group(1)) * 60
                                        else:
                                            num_match = re.search(r'(\d+)', duration_str)
                                            if num_match:
                                                duration_minutes = int(num_match.group(1))
                                else:
                                    # Just a JSON array, no duration
                                    times = json.loads(args_str)
                            except json.JSONDecodeError:
                                # Fall through to simple parsing
                                pass
                        
                        # If not parsed as JSON, try simple format: "5pm, 1 hour" or just "5pm"
                        if not times:
                            # Split by comma, but be careful with quoted strings
                            parts = []
                            current_part = ""
                            in_quotes = False
                            quote_char = None
                            
                            for char in args_str:
                                if char in ['"', "'"] and (not in_quotes or char == quote_char):
                                    in_quotes = not in_quotes
                                    quote_char = char if in_quotes else None
                                    current_part += char
                                elif char == ',' and not in_quotes:
                                    if current_part.strip():
                                        parts.append(current_part.strip())
                                    current_part = ""
                                else:
                                    current_part += char
                            
                            if current_part.strip():
                                parts.append(current_part.strip())
                            
                            if parts:
                                # First part is the time
                                time_str = parts[0].strip().strip('"\'[]')
                                times = [time_str]
                                
                                # Second part (if exists) is duration
                                if len(parts) > 1:
                                    duration_str = parts[1].strip().strip('"\'')
                                    duration_str = duration_str.lower()
                                    if 'hour' in duration_str:
                                        hours_match = re.search(r'(\d+)', duration_str)
                                        if hours_match:
                                            duration_minutes = int(hours_match.group(1)) * 60
                                    else:
                                        num_match = re.search(r'(\d+)', duration_str)
                                        if num_match:
                                            duration_minutes = int(num_match.group(1))
                            else:
                                # No comma, just a single time string
                                times = [args_str.strip().strip('"\'[]')]
                        
                        # Ensure we have at least one time
                        if not times:
                            times = [args_str.strip().strip('"\'[]')]
                        
                        # Call check_availability
                        result = self.tools["calendar"].check_availability(
                            preferred_times=times,
                            duration_minutes=duration_minutes
                        )
                        
                        tool_results["calendar_check_availability"] = result
                        
                        # Check for errors
                        if not result.get("success"):
                            error_msg = result.get("error", "Unknown error")
                            if error_msg == "calendar_not_connected":
                                final_response = "I'd love to check your calendar, but it looks like Google Calendar isn't connected yet. 🔌 Let's get that set up so I can help you stay organized!"
                            else:
                                final_response = f"Hmm, I hit a snag checking your calendar: {error_msg}. Mind if we try that again?"
                            
                            return {
                                "response": final_response,
                                "tool_results": tool_results
                            }
                        
                        # Build tool results summary for LLM
                        available_slots = result.get("available_slots", [])
                        tool_results_text = f"\n\n[TOOL RESULTS from calendar.check_availability()]\n"
                        
                        available_times = [slot for slot in available_slots if slot.get("available")]
                        unavailable_times = [slot for slot in available_slots if not slot.get("available")]
                        
                        if available_times:
                            tool_results_text += f"✅ Available times:\n"
                            for slot in available_times:
                                tool_results_text += f"- {slot.get('formatted_time', slot.get('time', 'Unknown'))}\n"
                        
                        if unavailable_times:
                            tool_results_text += f"❌ Unavailable times:\n"
                            for slot in unavailable_times:
                                tool_results_text += f"- {slot.get('formatted_time', slot.get('time', 'Unknown'))}\n"
                        
                        if not available_slots:
                            tool_results_text += "No time slots checked.\n"
                        
                        tool_results_text += "[END TOOL RESULTS]\n\n"
                        tool_results_text += "Now craft a response with your personality based on these results!"
                        
                        # Get LLM to generate final response with tool results
                        final_prompt = f"{conversation_context}\n{response_text}\n{tool_results_text}\nAssistant:"
                        
                        final_llm_response = LLMProviderFactory.generate_with_tracking(
                            prompt=final_prompt,
                            tenant=self.tenant,
                            system_prompt=full_system_prompt,
                            temperature=0.7,
                        )
                        
                        return {
                            "response": final_llm_response.content.strip(),
                            "tool_results": tool_results
                        }
                    
                    except Exception as e:
                        logger.error(f"Failed to execute check_availability: {e}", exc_info=True)
                        # Fall through to regular response
            
            if tool_match:
                tool_name = tool_match.group(1)
                logger.info(f"LLM requested tool: calendar.{tool_name}()")
                
                try:
                    # ✅ SPEED OPTIMIZATION: Check cache first (60s TTL)
                    from datetime import datetime, timedelta
                    cache_key = f"calendar_{tool_name}"
                    now = datetime.now()
                    
                    # Check if we have valid cached data
                    if cache_key in self._calendar_cache and cache_key in self._cache_timestamps:
                        cache_age = (now - self._cache_timestamps[cache_key]).total_seconds()
                        if cache_age < 60:  # 60 second cache
                            logger.info(f"Using cached result for {tool_name} (age: {cache_age:.1f}s)")
                            result = self._calendar_cache[cache_key]
                            tool_results[cache_key] = result
                        else:
                            # Cache expired, fetch fresh data
                            result = self._execute_calendar_tool(tool_name)
                            self._calendar_cache[cache_key] = result
                            self._cache_timestamps[cache_key] = now
                            tool_results[cache_key] = result
                    else:
                        # No cache, fetch fresh data
                        result = self._execute_calendar_tool(tool_name)
                        self._calendar_cache[cache_key] = result
                        self._cache_timestamps[cache_key] = now
                        tool_results[cache_key] = result
                    
                    # Check for errors
                    if not result.get("success"):
                        error_msg = result.get("error", "Unknown error")
                        if error_msg == "calendar_not_connected":
                            final_response = "I'd love to check your calendar, but it looks like Google Calendar isn't connected yet. 🔌 Let's get that set up so I can help you stay organized!"
                        else:
                            final_response = f"Hmm, I hit a snag checking your calendar: {error_msg}. Mind if we try that again?"
                        
                        return {
                            "response": final_response,
                            "tool_results": tool_results
                        }
                    
                    # Build tool results summary for LLM
                    events = result.get("events", [])
                    tool_results_text = f"\n\n[TOOL RESULTS from calendar.{tool_name}()]\n"
                    tool_results_text += f"Found {len(events)} meeting(s):\n"
                    for event in events:
                        tool_results_text += f"- {event.get('title', 'Untitled')} at {event.get('start_time', 'Unknown time')}\n"
                    if not events:
                        tool_results_text += "(No meetings found)\n"
                    tool_results_text += "[END TOOL RESULTS]\n\n"
                    tool_results_text += "Now craft a response with your personality based on these results!"
                    
                    # Get LLM to generate final response with tool results
                    final_prompt = f"{conversation_context}\n{response_text}\n{tool_results_text}\nAssistant:"
                    
                    final_llm_response = LLMProviderFactory.generate_with_tracking(
                        prompt=final_prompt,
                        tenant=self.tenant,
                        system_prompt=full_system_prompt,
                        temperature=0.8,  # Slightly higher for more personality
                    )
                    
                    final_response = final_llm_response.content.strip()
                    
                    return {
                        "response": final_response,
                        "tool_results": tool_results
                    }
                    
                except Exception as e:
                    logger.error(f"Error executing tool: {e}", exc_info=True)
                    return {
                        "response": f"Oops! I ran into a technical hiccup: {str(e)}. Let's try that again?",
                        "tool_results": {"error": str(e)}
                    }
            
            # Handle meeting tool calls
            if meeting_tool_match:
                try:
                    # Determine which meeting tool was called
                    full_match = meeting_tool_match.group(0)
                    args = meeting_tool_match.group(1) if meeting_tool_match.lastindex and meeting_tool_match.lastindex >= 1 else None
                    
                    logger.info(f"LLM requested meeting tool: {full_match}")
                    
                    if 'list_meetings' in full_match:
                        limit = int(args) if args and args.strip().isdigit() else 10
                        result = self.tools["meeting"].list_meetings(limit=limit)
                        tool_results["meeting_list"] = result
                        
                        # Build tool results summary for LLM
                        meetings = result.get("meetings", [])
                        tool_results_text = f"\n\n[TOOL RESULTS from meeting.list_meetings()]\n"
                        tool_results_text += f"Found {len(meetings)} meeting(s):\n"
                        for m in meetings:
                            tool_results_text += f"- {m.get('title', 'Untitled')} (ID: {m.get('id', 'unknown')}) - {m.get('started_at', 'Unknown date')}\n"
                        if not meetings:
                            tool_results_text += "(No meetings found)\n"
                        tool_results_text += "[END TOOL RESULTS]\n\n"
                        tool_results_text += "Now craft a response with your personality based on these results!"
                        
                        # Get LLM to generate final response
                        final_prompt = f"{conversation_context}\n{response_text}\n{tool_results_text}\nAssistant:"
                        final_llm_response = LLMProviderFactory.generate_with_tracking(
                            prompt=final_prompt,
                            tenant=self.tenant,
                            system_prompt=full_system_prompt,
                            temperature=0.8,
                        )
                        return {
                            "response": final_llm_response.content.strip(),
                            "tool_results": tool_results
                        }
                    
                    elif 'get_meeting_transcript' in full_match:
                        # Parse arguments - could be title, date, or both
                        args_clean = args.strip().strip('"\'') if args else None
                        if not args_clean:
                            return {
                                "response": "I need a meeting title or date to get the transcript. Could you provide the meeting title or date?",
                                "tool_results": {}
                            }
                        
                        # Try to parse as date first (YYYY-MM-DD, today, yesterday)
                        meeting_title = None
                        meeting_date = None
                        
                        # Check if it looks like a date
                        date_lower = args_clean.lower().strip()
                        if date_lower in ['today', 'yesterday']:
                            meeting_date = date_lower
                        elif re.match(r'^\d{4}-\d{2}-\d{2}$', args_clean):
                            meeting_date = args_clean
                        else:
                            # Treat as title
                            meeting_title = args_clean
                        
                        result = self.tools["meeting"].get_meeting_transcript(
                            meeting_title=meeting_title,
                            meeting_date=meeting_date
                        )
                        tool_results["meeting_transcript"] = result
                        
                        if not result.get("success"):
                            error_msg = result.get("error", "Unknown error")
                            return {
                                "response": f"I couldn't find that meeting transcript: {error_msg}",
                                "tool_results": tool_results
                            }
                        
                        meeting_data = result.get("meeting", {})
                        transcript = meeting_data.get("transcript", "")
                        tool_results_text = f"\n\n[TOOL RESULTS from meeting.get_meeting_transcript()]\n"
                        tool_results_text += f"Meeting: {meeting_data.get('title', 'Untitled')}\n"
                        tool_results_text += f"Date: {meeting_data.get('started_at', 'Unknown')}\n"
                        tool_results_text += f"Transcript ({len(transcript)} characters):\n{transcript[:1000]}{'...' if len(transcript) > 1000 else ''}\n"
                        tool_results_text += "[END TOOL RESULTS]\n\n"
                        tool_results_text += "Now craft a response with your personality based on these results!"
                        
                        final_prompt = f"{conversation_context}\n{response_text}\n{tool_results_text}\nAssistant:"
                        final_llm_response = LLMProviderFactory.generate_with_tracking(
                            prompt=final_prompt,
                            tenant=self.tenant,
                            system_prompt=full_system_prompt,
                            temperature=0.8,
                        )
                        return {
                            "response": final_llm_response.content.strip(),
                            "tool_results": tool_results
                        }
                    
                    elif 'search_meetings' in full_match:
                        query = args.strip().strip('"\'') if args else ""
                        if not query:
                            return {
                                "response": "I need a search query to find meetings. What would you like to search for?",
                                "tool_results": {}
                            }
                        result = self.tools["meeting"].search_meetings(query=query)
                        tool_results["meeting_search"] = result
                        
                        meetings = result.get("meetings", [])
                        tool_results_text = f"\n\n[TOOL RESULTS from meeting.search_meetings('{query}')]\n"
                        tool_results_text += f"Found {len(meetings)} meeting(s) matching '{query}':\n"
                        for m in meetings:
                            preview = m.get('transcript_preview', '')[:100]
                            tool_results_text += f"- {m.get('title', 'Untitled')} (ID: {m.get('id', 'unknown')}) - {m.get('started_at', 'Unknown date')}\n"
                            if preview:
                                tool_results_text += f"  Preview: {preview}...\n"
                        if not meetings:
                            tool_results_text += f"No meetings found matching '{query}'\n"
                        tool_results_text += "[END TOOL RESULTS]\n\n"
                        tool_results_text += "Now craft a response with your personality based on these results!"
                        
                        final_prompt = f"{conversation_context}\n{response_text}\n{tool_results_text}\nAssistant:"
                        final_llm_response = LLMProviderFactory.generate_with_tracking(
                            prompt=final_prompt,
                            tenant=self.tenant,
                            system_prompt=full_system_prompt,
                            temperature=0.8,
                        )
                        return {
                            "response": final_llm_response.content.strip(),
                            "tool_results": tool_results
                        }
                    
                    elif 'get_recent_meetings' in full_match:
                        limit = int(args) if args and args.strip().isdigit() else 5
                        result = self.tools["meeting"].get_recent_meetings(limit=limit)
                        tool_results["meeting_recent"] = result
                        
                        meetings = result.get("meetings", [])
                        tool_results_text = f"\n\n[TOOL RESULTS from meeting.get_recent_meetings()]\n"
                        tool_results_text += f"Found {len(meetings)} recent meeting(s):\n"
                        for m in meetings:
                            tool_results_text += f"- {m.get('title', 'Untitled')} (ID: {m.get('id', 'unknown')}) - {m.get('started_at', 'Unknown date')}\n"
                        if not meetings:
                            tool_results_text += "(No recent meetings found)\n"
                        tool_results_text += "[END TOOL RESULTS]\n\n"
                        tool_results_text += "Now craft a response with your personality based on these results!"
                        
                        final_prompt = f"{conversation_context}\n{response_text}\n{tool_results_text}\nAssistant:"
                        final_llm_response = LLMProviderFactory.generate_with_tracking(
                            prompt=final_prompt,
                            tenant=self.tenant,
                            system_prompt=full_system_prompt,
                            temperature=0.8,
                        )
                        return {
                            "response": final_llm_response.content.strip(),
                            "tool_results": tool_results
                        }
                    
                except Exception as e:
                    logger.error(f"Error executing meeting tool: {e}", exc_info=True)
                    return {
                        "response": f"Oops! I ran into a technical hiccup accessing meeting transcripts: {str(e)}. Let's try that again?",
                        "tool_results": {"error": str(e)}
                    }
        
        # No tool call needed, return LLM response directly
        return {
            "response": response_text,
            "tool_results": tool_results
        }
    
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
        
        current_transcript = self.conversation.transcript or ""
        new_transcript = f"{current_transcript}\n\nUser: {user_message}\nAssistant: {assistant_response}"
        self.conversation.transcript = new_transcript
        
        self.conversation.sentiment = self._analyze_sentiment(user_message)
        self.conversation.urgency_level = self._detect_urgency(user_message)
        self.conversation.last_topic = user_message[:200]
        
        state = self.conversation.conversation_state or {}
        now_iso = timezone.now().isoformat()
        state["last_user_message"] = user_message[-500:]
        state["last_user_message_at"] = now_iso
        self.conversation.conversation_state = state
        
        self.conversation.save(
            update_fields=[
                'messages',
                'transcript',
                'sentiment',
                'urgency_level',
                'last_topic',
                'conversation_state',
            ]
        )

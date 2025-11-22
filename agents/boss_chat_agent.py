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
When you need calendar information, respond with a tool call in this EXACT format:

**TOOL_CALL: calendar.list_today()**
or
**TOOL_CALL: calendar.list_tomorrow()**
or
**TOOL_CALL: calendar.list_week()**

After I execute the tool, I'll provide you with the results, and you can then craft your response with personality.

Examples:
- User: "What's on my calendar today?" → You: "**TOOL_CALL: calendar.list_today()**"
- User: "Show me tomorrow's meetings" → You: "**TOOL_CALL: calendar.list_tomorrow()**"
- User: "What does this week look like?" → You: "**TOOL_CALL: calendar.list_week()**"

If you don't need a tool (e.g., casual conversation), just respond normally with your personality!
"""
        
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
        
        # Get LLM response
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
            tool_match = re.search(r'\*\*TOOL_CALL:\s*calendar\.(list_today|list_tomorrow|list_week)\(\)\*\*', response_text)
            
            if tool_match:
                tool_name = tool_match.group(1)
                logger.info(f"LLM requested tool: calendar.{tool_name}()")
                
                try:
                    # Execute the requested tool
                    if tool_name == "list_today":
                        result = self.tools["calendar"].list_today()
                    elif tool_name == "list_tomorrow":
                        result = self.tools["calendar"].list_tomorrow()
                    elif tool_name == "list_week":
                        result = self.tools["calendar"].list_week()
                    else:
                        result = {"success": False, "error": "Unknown tool"}
                    
                    tool_results[f"calendar_{tool_name}"] = result
                    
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
        
        # Also update legacy transcript field
        current_transcript = self.conversation.transcript or ""
        new_transcript = f"{current_transcript}\n\nUser: {user_message}\nAssistant: {assistant_response}"
        self.conversation.transcript = new_transcript
        
        self.conversation.save(update_fields=['messages', 'transcript'])

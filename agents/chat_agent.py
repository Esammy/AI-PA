"""
Chat Agent - Handles text-based conversations for meeting booking.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from django.utils import timezone

from llm.factory import LLMProviderFactory
from tenancy.models import Contact, Conversation
from django.apps import apps
import re

from .base_agent import BaseAgent

logger = logging.getLogger(__name__)


class ChatAgent(BaseAgent):
    """
    Chat Agent handles text-based conversations.
    
    Maintains conversation context, processes user messages,
    and converts natural language to structured requests for the Orchestrator.
    """

    def __init__(self, tenant, conversation_id: str | None = None, **kwargs):
        """
        Initialize Chat Agent.
        
        Args:
            tenant: Tenant instance
            conversation_id: Optional existing conversation ID to continue
            **kwargs: Additional configuration
        """
        super().__init__(tenant, **kwargs)
        self.conversation_id = conversation_id
        self.conversation: Conversation | None = None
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
                "structured_data": {...},  # If ready to send to orchestrator
                "conversation_id": "uuid",
                "needs_more_info": bool,  # Whether more questions needed
            }
        """
        user_message = input_data.get("message", "")
        if not user_message:
            return {
                "success": False,
                "error": "Message is required",
            }

        # Resolve agent_role and policy
        agent_role = input_data.get("agent_role") or (context or {}).get("agent_role") or "public_assistant"
        capability_policy = self._load_capability_policy(agent_role)

        # Get or create conversation
        if not self.conversation:
            self.conversation = Conversation.objects.create(
                tenant=self.tenant,
                channel=Conversation.CHANNEL_CHAT,
                subject="Meeting Booking Conversation",
                transcript=f"User: {user_message}",
                agent_role=agent_role,
            )
            self.conversation_id = str(self.conversation.id)
        else:
            # Ensure conversation has agent_role set (for older rows)
            if not getattr(self.conversation, "agent_role", None):
                self.conversation.agent_role = agent_role
                self.conversation.save(update_fields=["agent_role"])

        # Get conversation history
        conversation_history = self._get_conversation_history()

        # Redact context for public role if required by policy
        conversation_history = self._apply_redaction(conversation_history, capability_policy)
        user_message_redacted = self._apply_redaction([{"role": "user", "content": user_message}], capability_policy)[0]["content"]

        # Generate response using LLM
        try:
            response = self._generate_response(user_message_redacted, conversation_history, input_data, capability_policy)
            # Post-LLM output redaction (defense in depth) for public role
            if (capability_policy or {}).get("redaction_rules"):
                response_text = response.get("response", "")
                response_text = self._apply_output_redaction(response_text, capability_policy)
                response["response"] = response_text
            
            # Update conversation transcript
            self._update_transcript(user_message, response["response"])
            
            # Check if we have enough info to structure request
            structured_data = self._extract_structured_data(conversation_history + [
                {"role": "user", "content": user_message},
                {"role": "assistant", "content": response["response"]},
            ])

            return {
                "success": True,
                "response": response["response"],
                "structured_data": structured_data,
                "conversation_id": self.conversation_id,
                "needs_more_info": not structured_data.get("ready_for_booking", False),
            }

        except Exception as e:
            logger.error(f"Chat agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "conversation_id": self.conversation_id,
            }

    def _get_conversation_history(self) -> list[Dict[str, str]]:
        """Get conversation history for context."""
        if not self.conversation or not self.conversation.transcript:
            return []

        # Parse transcript into message history
        # Format: "User: message\nAssistant: response\n\nUser: message2..."
        messages = []
        transcript = self.conversation.transcript.strip()
        
        # Split by double newlines (message separators) or single newlines with role prefixes
        parts = transcript.split('\n\n')
        
        for part in parts:
            part = part.strip()
            if not part:
                continue
            
            # Check if it starts with "User:" or "Assistant:"
            if part.startswith('User:'):
                content = part.replace('User:', '').strip()
                if content:
                    messages.append({"role": "user", "content": content})
            elif part.startswith('Assistant:'):
                content = part.replace('Assistant:', '').strip()
                if content:
                    messages.append({"role": "assistant", "content": content})
            else:
                # If no prefix, try to split by single newline
                lines = part.split('\n')
                for line in lines:
                    line = line.strip()
                    if line.startswith('User:'):
                        content = line.replace('User:', '').strip()
                        if content:
                            messages.append({"role": "user", "content": content})
                    elif line.startswith('Assistant:'):
                        content = line.replace('Assistant:', '').strip()
                        if content:
                            messages.append({"role": "assistant", "content": content})
        
        return messages

    def _build_system_prompt(self) -> str:
        """
        Build system prompt using agent configuration if available.
        
        Returns:
            System prompt string
        """
        # Get boss name from tenant
        boss_name = self.tenant.name or "the executive"
        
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
Your job is to help people book meetings with {boss_name}.

Important context:
- You work FOR {boss_name} (you are their AI assistant)
- People contacting you want to book meetings WITH {boss_name}
- Never refer to "{boss_name}" as "your boss" - they are the person you serve
- The person booking the meeting is a guest/visitor, not someone with their own boss{tone_instruction}

Your job is to:
1. Greet users warmly
2. Distinguish between:
   - QUERIES: When users ask about availability ("Is the boss available?", "Will he be free tomorrow?", "Can I check his schedule?")
   - BOOKING REQUESTS: When users want to actually book ("I want to book a meeting", "Schedule a meeting", "Book an appointment")
3. For QUERIES: Just answer the question about availability - DO NOT book anything
4. For BOOKING REQUESTS: Ask for necessary information (name, email, meeting purpose, preferred time)
5. Be conversational and helpful
6. Once you have all information for a booking, confirm the details

IMPORTANT: 
- If someone asks "Is the boss available?" or "Will he be free?", they are ASKING, not requesting to book
- Only proceed with booking when the user explicitly wants to book or schedule
- When in doubt, ask for clarification: "Would you like me to check availability, or would you like to book a meeting?"
- You MUST NOT claim availability or non-availability from assumptions or memory. You do NOT know the current time or schedule by yourself.
- Before stating that a time is available or busy, explicitly trigger an availability check via the calendar tool and wait for tool results.
- Do NOT present specific times (e.g., "10:00 AM", "2:00 PM") unless they were confirmed by a tool call result in this conversation.
- If the user asks about availability but has not provided a time, ask for preferred times and then check using the tool; otherwise, provide a safe response that verification is needed.
- Always treat time interpretation as user-local and rely on the calendar tool for timezone handling; do not guess the current time.

Keep responses concise and natural. Ask one question at a time if possible.
Examples:
- Query: "Is {boss_name} available tomorrow?" → "Let me check {boss_name}'s availability for tomorrow..."
- Booking: "I want to book a meeting" → "I'd be happy to help you book a meeting with {boss_name}!"
- Booking: "Schedule a meeting" → "Let me help you schedule a meeting with {boss_name}."{custom_instructions}
"""
        return system_prompt

    def _generate_response(
        self,
        user_message: str,
        conversation_history: list[Dict[str, str]],
        input_data: Dict[str, Any],
        capability_policy: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        """Generate LLM response for the conversation."""
        system_prompt = self._build_system_prompt()

        # Build conversation context with proper message history
        # Include recent conversation history (last 10 messages for better context)
        messages_for_llm = []
        
        # Determine context window based on policy
        max_tokens = (capability_policy or {}).get("context_max_tokens") or 2048
        # Approximate messages to keep based on tokens (very rough heuristic)
        msgs_to_keep = max(10, min(20, max_tokens // 150))

        # Add conversation history (bounded by msgs_to_keep)
        if conversation_history:
            for msg in conversation_history[-msgs_to_keep:]:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if content.strip():  # Only add non-empty messages
                    messages_for_llm.append(f"{role.title()}: {content}")

        # Add current user message
        messages_for_llm.append(f"User: {user_message}")
        messages_for_llm.append("Assistant:")

        # Build full prompt with conversation context
        conversation_context = "\n".join(messages_for_llm)
        
        # Include a reminder about what information we already have
        context_summary = ""
        if conversation_history:
            # Extract key information from history
            all_text = " ".join([msg.get("content", "") for msg in conversation_history])
            if any(keyword in all_text.lower() for keyword in ["name is", "my name", "i'm", "i am"]):
                context_summary += "\nNote: The user has already provided their name in previous messages. "
            if any(keyword in all_text.lower() for keyword in ["email", "@"]):
                context_summary += "The user has already provided their email. "
            if any(keyword in all_text.lower() for keyword in ["meeting", "purpose", "about"]):
                context_summary += "The user has already discussed the meeting purpose. "
        
        # Detect if this is a query vs booking request
        user_message_lower = user_message.lower()
        is_query = any(keyword in user_message_lower for keyword in [
            "is the boss available", "will he be free", "is he free", "can i check",
            "what times", "when is", "availability", "schedule", "free time"
        ])
        is_booking = any(keyword in user_message_lower for keyword in [
            "book", "schedule", "set up", "arrange", "make an appointment"
        ])
        
        query_instruction = ""
        if is_query and not is_booking:
            query_instruction = "\n\nIMPORTANT: The user is ASKING about availability, NOT requesting to book. Just answer their question about availability. DO NOT proceed with booking or ask for booking information."
        
        full_prompt = f"""{conversation_context}

{context_summary}

{query_instruction}

Remember: You should NOT ask for information that has already been provided in the conversation above. Use the information from previous messages to avoid repeating questions."""
        
        # Get LLM response
        llm_temp = (capability_policy or {}).get("llm_temperature_override")
        llm_response = LLMProviderFactory.generate_with_tracking(
            prompt=full_prompt,
            tenant=self.tenant,
            system_prompt=system_prompt,
            temperature=llm_temp if llm_temp is not None else 0.7,
        )

        return {
            "response": llm_response.content,
        }

    def _extract_structured_data(self, conversation_history: list[Dict[str, str]]) -> Dict[str, Any]:
        """
        Extract structured data from conversation.
        
        Uses LLM to analyze conversation and extract booking information.
        """
        # Build conversation text
        conversation_text = "\n".join([
            f"{msg.get('role', 'user').title()}: {msg.get('content', '')}"
            for msg in conversation_history
        ])

        extraction_prompt = f"""Analyze this conversation and extract meeting booking information.

            Conversation:
            {conversation_text}

            CRITICAL: Distinguish between QUERIES and BOOKING REQUESTS:
            - QUERY: User is asking about availability ("Is the boss available?", "Will he be free?", "Can I check his schedule?", "What times is he free?")
            - BOOKING REQUEST: User wants to actually book ("I want to book", "Schedule a meeting", "Book an appointment", "Set up a meeting")

            Extract the following information if available:
            - contact_name: User's name
            - contact_email: User's email
            - contact_phone: User's phone number (if mentioned)
            - meeting_purpose: What the meeting is about
            - preferred_times: When they want to meet (list of preferred times). 
              IMPORTANT: If user confirms a time like "10 AM is fine", extract it as "tomorrow 10 AM" 
              if the conversation context suggests tomorrow, or include the date context.
              Always include date context (e.g., "tomorrow 10 AM", "next week Monday 2pm") when possible.
            - intent: 
              * "query" if user is just asking about availability (DO NOT book)
              * "check_availability" if user wants to check availability without booking
              * "book_meeting" ONLY if user explicitly wants to book/schedule
            - ready_for_booking: true ONLY if intent is "book_meeting" AND all required fields (name, email, purpose) are present

            Respond in JSON format:
            {{
                "contact_name": "name or null",
                "contact_email": "email or null",
                "contact_phone": "phone or null",
                "meeting_purpose": "purpose or null",
                "preferred_times": ["time1", "time2"] or [],
                "intent": "book_meeting" or "query" or "check_availability",
                "ready_for_booking": false  // Only true if intent is "book_meeting" AND all required info is present
            }}
            
            Examples:
            - "Is the boss available tomorrow?" → {{"intent": "query", "ready_for_booking": false}}
            - "Will he be free next week?" → {{"intent": "query", "ready_for_booking": false}}
            - "I want to book a meeting" → {{"intent": "book_meeting", "ready_for_booking": false}} (needs more info)
            - "Book a meeting tomorrow at 2pm, my name is John, email is john@example.com" → {{"intent": "book_meeting", "ready_for_booking": true}}
            - "10 AM is fine by me" (after discussing tomorrow) → {{"preferred_times": ["tomorrow 10 AM"], "intent": "book_meeting"}}
            - "2pm works for me" (after discussing tomorrow) → {{"preferred_times": ["tomorrow 2pm"], "intent": "book_meeting"}}"""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=extraction_prompt,
                tenant=self.tenant,
                system_prompt="You are a data extraction assistant. Extract structured data from conversations.",
                temperature=0.3,  # Lower temperature for more consistent extraction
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

        # Fallback: return basic structure
        return {
            "intent": "book_meeting",
            "ready_for_booking": False,
        }

    def _update_transcript(self, user_message: str, assistant_response: str):
        """Update conversation transcript."""
        if not self.conversation:
            return

        current_transcript = self.conversation.transcript or ""
        new_transcript = f"{current_transcript}\n\nUser: {user_message}\nAssistant: {assistant_response}"
        
        self.conversation.transcript = new_transcript
        # Always ensure agent_role remains set
        if not getattr(self.conversation, "agent_role", None):
            self.conversation.agent_role = "public_assistant"
            self.conversation.save(update_fields=['transcript', 'agent_role'])
        else:
            self.conversation.save(update_fields=['transcript'])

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

        # Create contact with just name if no email/phone
        contact = Contact.objects.create(
            tenant=self.tenant,
            first_name=name.split()[0] if name else "",
            last_name=" ".join(name.split()[1:]) if len(name.split()) > 1 else "",
            source=Contact.SOURCE_WEB,
        )
        return contact

    def _load_capability_policy(self, agent_role: str) -> Dict[str, Any]:
        """Load CapabilityPolicy for tenant and role, if any."""
        try:
            CapabilityPolicy = apps.get_model('tenancy', 'CapabilityPolicy')
            policy = CapabilityPolicy.objects.for_tenant(self.tenant).filter(agent_role=agent_role).first()
            if not policy:
                return {}
            return {
                "agent_role": policy.agent_role,
                "allowed_tools": policy.allowed_tools or [],
                "redaction_rules": policy.redaction_rules or {},
                "context_max_tokens": policy.context_max_tokens or 2048,
                "llm_temperature_override": policy.llm_temperature_override,
            }
        except Exception as e:
            logger.warning(f"Failed to load CapabilityPolicy: {e}")
            return {}

    def _apply_redaction(self, messages: list[Dict[str, str]], capability_policy: Dict[str, Any] | None) -> list[Dict[str, str]]:
        """Apply basic redaction for public role based on policy rules."""
        if not capability_policy:
            return messages
        redaction = capability_policy.get("redaction_rules") or {}
        if not redaction:
            return messages

        strip_internal_emails = redaction.get("strip_internal_emails", False)
        if not strip_internal_emails:
            return messages

        # Simple email redaction (replace emails with [redacted])
        email_pattern = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
        redacted = []
        for msg in messages:
            content = msg.get("content", "")
            if content:
                content = email_pattern.sub("[redacted]", content)
            redacted.append({"role": msg.get("role", "user"), "content": content})
        return redacted

    def _apply_output_redaction(self, text: str, capability_policy: Dict[str, Any] | None) -> str:
        """Redact sensitive patterns in LLM output for public role."""
        if not capability_policy:
            return text
        redaction = capability_policy.get("redaction_rules") or {}
        if not redaction:
            return text
        if redaction.get("strip_internal_emails", False):
            email_pattern = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
            text = email_pattern.sub("[redacted]", text)
        return text

"""
Public Chat Agent Utilities

All utility functions for the public chat agent.
Keeps the main agent file simple and easy to debug.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict, List, Optional
from concurrent.futures import ThreadPoolExecutor

from django.utils import timezone

from tenancy.models import Conversation, ROLE_PUBLIC_ASSISTANT
from core.input_validation import (
    validate_email,
    validate_name,
    InputValidationError,
)

logger = logging.getLogger(__name__)

# Constants
DEFAULT_MEETING_DURATION = 30
HISTORY_LIMIT = 15
EMAIL_POOL_WORKERS = 2


def safe_validate_email(email: str) -> str:
    """Validate email, return empty string if invalid."""
    if not email:
        return ""
    try:
        return validate_email(email)
    except InputValidationError:
        logger.debug(f"Invalid email provided: {email}")
        return ""


def safe_validate_name(name: str) -> str:
    """Validate name, return empty string if invalid."""
    if not name:
        return ""
    try:
        return validate_name(name)
    except InputValidationError:
        logger.debug(f"Invalid name provided: {name}")
        return ""


def get_conversation_history(conversation: Optional[Conversation]) -> List[Dict[str, str]]:
    """Get structured conversation history."""
    if not conversation:
        return []
    
    # Use structured messages if available
    if hasattr(conversation, "messages") and conversation.messages:
        return [
            {"role": msg["role"], "content": msg["content"]}
            for msg in conversation.messages[-HISTORY_LIMIT:]
            if msg.get("content")
        ]
    
    # Fallback: parse transcript
    transcript = (conversation.transcript or "").strip()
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


def load_conversation(tenant, conversation_id: Optional[str]) -> Optional[Conversation]:
    """Load existing conversation if ID provided."""
    if not conversation_id:
        return None
    
    try:
        # Only public-assistant conversations: anonymous visitors must never
        # be able to load (or append to) the boss's private conversations.
        return Conversation.objects.for_tenant(tenant).get(
            id=conversation_id,
            agent_role=ROLE_PUBLIC_ASSISTANT,
        )
    except Conversation.DoesNotExist:
        logger.warning(f"Conversation {conversation_id} not found")
        return None
    except Exception as e:
        logger.error(f"Failed to load conversation: {e}")
        return None


def create_conversation(tenant, user_message: str) -> Conversation:
    """Create a new conversation."""
    return Conversation.objects.create(
        tenant=tenant,
        channel=Conversation.CHANNEL_CHAT,
        subject="Meeting Booking Chat",
        transcript=f"User: {user_message}",
        agent_role="public_assistant",
    )


def update_conversation(
    conversation: Conversation,
    user_message: str,
    assistant_response: str
) -> None:
    """Update conversation with new messages."""
    if not conversation:
        return
    
    try:
        timestamp = timezone.now().isoformat()
        
        # Update structured messages
        if hasattr(conversation, "messages"):
            messages = conversation.messages or []
            messages.extend([
                {"role": "user", "content": user_message, "timestamp": timestamp},
                {"role": "assistant", "content": assistant_response, "timestamp": timestamp},
            ])
            
            # Trim to limit
            if len(messages) > HISTORY_LIMIT * 2:
                messages = messages[-HISTORY_LIMIT * 2:]
            
            conversation.messages = messages
        
        # Update transcript (legacy support)
        transcript = conversation.transcript or ""
        conversation.transcript = (
            f"{transcript}\n\nUser: {user_message}\n\nAssistant: {assistant_response}"
        )
        
        conversation.save()
    
    except Exception as e:
        logger.error(f"Failed to update conversation: {e}", exc_info=True)


def is_calendar_connected(tenant) -> bool:
    """Check if Google Calendar is connected."""
    try:
        from tenancy.models import ServiceConnection
        return ServiceConnection.objects.filter(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
            is_active=True,
        ).exists()
    except Exception as e:
        logger.error(f"Failed to check calendar connection: {e}")
        return False


def generate_common_slots(tenant) -> List[str]:
    """Generate common time slots for availability checks."""
    common_times = ["9am", "10am", "11am", "2pm", "3pm", "4pm"]
    
    # Get timezone
    try:
        tz = tenant.get_timezone() if callable(getattr(tenant, "get_timezone", None)) else timezone.get_current_timezone()
    except:
        tz = timezone.get_current_timezone()
    
    tomorrow = timezone.now().astimezone(tz) + timedelta(days=1)
    
    return [f"tomorrow {time}" for time in common_times]


def is_availability_query(message: str) -> bool:
    """Check if user is asking about availability."""
    msg_lower = message.lower()
    keywords = [
        "available", "availability", "free", "what time", "when can",
        "what times", "when are you", "when is", "open slots"
    ]
    return any(kw in msg_lower for kw in keywords)


def get_welcome_message(tenant_name: str) -> str:
    """Generate welcome message for new conversations."""
    return (
        f"👋 Welcome! I'm {tenant_name}'s AI assistant. I'm here to help you schedule meetings.\n\n"
        "⏰ **Important Timezone Notice:**\n"
        "Due to timezone differences (UTC vs WAT), for example:\n"
        "- If you want a meeting at **2 PM**, please say **1 PM** when booking\n"
        "- If you want a meeting at **3 PM**, please say **2 PM** when booking\n"
        "- This accounts for the UTC to WAT (West Africa Time) time difference\n\n"
        "How can I help you today? You can ask me to:\n"
        "• Check availability\n"
        "• Book a meeting\n"
    )


def send_confirmation_email_async(
    email_tool,
    email_executor: ThreadPoolExecutor,
    to_email: str,
    to_name: Optional[str],
    meeting_details: Dict[str, Any],
    agent_results: Dict[str, Any],
) -> None:
    """Send confirmation email asynchronously."""
    def _send():
        try:
            result = email_tool.send_confirmation(
                to_email=to_email,
                to_name=to_name or "",
                meeting_details=meeting_details
            )
            agent_results["email"] = result
        except Exception as e:
            logger.error(f"Email send failed: {e}", exc_info=True)
            agent_results["email"] = {"success": False, "error": str(e)}
    
    try:
        email_executor.submit(_send)
    except Exception as e:
        logger.error(f"Failed to schedule email: {e}")


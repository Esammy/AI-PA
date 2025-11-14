"""
Ingestion Agent - Processes and structures input from various channels.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from .base_agent import BaseAgent

logger = logging.getLogger(__name__)


class IngestionAgent(BaseAgent):
    """
    Ingestion Agent processes unstructured input and converts it to structured format.
    
    Primary function: Take raw input (chat messages, webhooks, etc.) and
    structure it for the Orchestrator.
    """

    def execute(self, input_data: Dict[str, Any], context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        Process input and structure it for Orchestrator.
        
        Args:
            input_data: Raw input from channel
                For chat: {"message": "...", "conversation_id": "..."}
                For webhook: Raw webhook payload
            context: Optional context
        
        Returns:
            {
                "success": bool,
                "structured_data": {
                    "intent": "book_meeting",
                    "contact_name": "...",
                    "contact_email": "...",
                    "meeting_purpose": "...",
                    "preferred_times": [...],
                },
                "channel": "chat" | "webhook" | "email",
            }
        """
        channel = input_data.get("channel", "chat")
        
        try:
            if channel == "chat":
                return self._process_chat_input(input_data)
            elif channel == "webhook":
                return self._process_webhook_input(input_data)
            elif channel == "email":
                return self._process_email_input(input_data)
            else:
                return {
                    "success": False,
                    "error": f"Unsupported channel: {channel}",
                }

        except Exception as e:
            logger.error(f"Ingestion agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }

    def _process_chat_input(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process chat input - already structured from Chat Agent."""
        # Chat Agent already structures the data, so we mostly pass it through
        structured_data = input_data.get("structured_data", {})
        
        return {
            "success": True,
            "structured_data": structured_data,
            "channel": "chat",
            "conversation_id": input_data.get("conversation_id"),
        }

    def _process_webhook_input(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process webhook input."""
        # Extract relevant fields from webhook payload
        structured_data = {
            "intent": "book_meeting",
            "contact_name": input_data.get("name") or input_data.get("contact_name"),
            "contact_email": input_data.get("email") or input_data.get("contact_email"),
            "contact_phone": input_data.get("phone") or input_data.get("contact_phone"),
            "meeting_purpose": input_data.get("purpose") or input_data.get("message") or input_data.get("subject"),
            "preferred_times": input_data.get("preferred_times", []),
            "ready_for_booking": bool(input_data.get("email") and input_data.get("name")),
        }

        return {
            "success": True,
            "structured_data": structured_data,
            "channel": "webhook",
        }

    def _process_email_input(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process email input (future implementation)."""
        # Placeholder for email processing
        return {
            "success": False,
            "error": "Email processing not yet implemented",
        }


"""
WhatsApp Tool - Provides WhatsApp messaging with access control.

Wraps notification services for WhatsApp messaging.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class WhatsAppTool(BaseTool):
    """
    WhatsApp Tool for sending messages.
    
    Provides access to WhatsApp messaging with permission-based control:
    - Public: No access (WhatsApp is for internal use only)
    - Boss: Can send WhatsApp messages
    """
    
    def __init__(self, tenant, access_level: str = BaseTool.ACCESS_PUBLIC):
        super().__init__(tenant, access_level)
        
        # Initialize WhatsApp service lazily
        self._whatsapp_service = None
    
    @property
    def whatsapp_service(self):
        """Lazy initialization of WhatsApp service."""
        if self._whatsapp_service is None:
            from services.notifications import WhatsAppService
            self._whatsapp_service = WhatsAppService()
        return self._whatsapp_service
    
    def get_permissions(self) -> Dict[str, List[str]]:
        """
        Define allowed operations per access level.
        
        Returns:
            Dict mapping access level to allowed operations
        """
        return {
            self.ACCESS_PUBLIC: [],  # No WhatsApp access for public
            self.ACCESS_BOSS: [
                "send_message",
                "send_template",
            ],
        }
    
    def send_message(
        self,
        to_number: str,
        message: str,
    ) -> Dict[str, Any]:
        """
        Send a WhatsApp message (boss only).
        
        Args:
            to_number: Recipient phone number (E.164 format, e.g., +1234567890)
            message: Message text to send
        
        Returns:
            Dict with success status and message SID
        """
        self._check_permission("send_message")
        
        logger.info(f"Sending WhatsApp message to: {to_number}")
        
        result = self.whatsapp_service.send_message(to_number, message)
        
        return result
    
    def send_template(
        self,
        to_number: str,
        template_name: str,
        template_params: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        """
        Send a WhatsApp template message (boss only).
        
        Args:
            to_number: Recipient phone number (E.164 format)
            template_name: Name of the approved WhatsApp template
            template_params: Parameters for the template
        
        Returns:
            Dict with success status and message SID
        """
        self._check_permission("send_template")
        
        logger.info(f"Sending WhatsApp template '{template_name}' to: {to_number}")
        
        # TODO: Implement template sending in WhatsAppService
        # Report failure: returning success here made the agent tell the
        # user a template was sent when nothing was sent.
        return {
            "success": False,
            "error": "not_implemented",
            "message": "WhatsApp template sending is not implemented yet",
        }
    
    def get_tool_schema(self) -> Dict[str, Any]:
        """
        Get tool schema for LLM function calling.
        
        Returns schema with operations available for current access level.
        """
        available_ops = self.get_available_operations()
        
        properties = {}
        
        if "send_message" in available_ops:
            properties["send_message"] = {
                "type": "object",
                "description": "Send a WhatsApp message",
                "properties": {
                    "to_number": {
                        "type": "string",
                        "description": "Recipient phone number in E.164 format (e.g., +1234567890)",
                    },
                    "message": {
                        "type": "string",
                        "description": "Message text to send",
                    },
                },
                "required": ["to_number", "message"],
            }
        
        if "send_template" in available_ops:
            properties["send_template"] = {
                "type": "object",
                "description": "Send a WhatsApp template message",
                "properties": {
                    "to_number": {
                        "type": "string",
                        "description": "Recipient phone number in E.164 format",
                    },
                    "template_name": {
                        "type": "string",
                        "description": "Name of the approved WhatsApp template",
                    },
                    "template_params": {
                        "type": "object",
                        "description": "Parameters for the template",
                    },
                },
                "required": ["to_number", "template_name"],
            }
        
        return {
            "name": "whatsapp",
            "description": "WhatsApp tool for sending messages",
            "operations": properties,
        }



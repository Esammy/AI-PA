"""
Email Tool - Provides email operations with access control.

Wraps EmailAgent methods and enforces permission-based access.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class EmailTool(BaseTool):
    """
    Email Tool for sending and managing emails.
    
    Provides access to email operations with permission-based control:
    - Public: Can only send templated confirmation emails
    - Boss: Can send any email and read emails
    """
    
    def __init__(self, tenant, access_level: str = BaseTool.ACCESS_PUBLIC):
        super().__init__(tenant, access_level)
        
        # Initialize email agent lazily
        self._email_agent = None
    
    @property
    def email_agent(self):
        """Lazy initialization of email agent."""
        if self._email_agent is None:
            from agents.email_agent import EmailAgent
            self._email_agent = EmailAgent(tenant=self.tenant)
        return self._email_agent
    
    def get_permissions(self) -> Dict[str, List[str]]:
        """
        Define allowed operations per access level.
        
        Returns:
            Dict mapping access level to allowed operations
        """
        return {
            self.ACCESS_PUBLIC: [
                "send_confirmation",  # Templated only
            ],
            self.ACCESS_BOSS: [
                "send_email",         # Full control
                "send_confirmation",  # Templated
                "read_emails",        # Read inbox
            ],
        }
    
    def send_confirmation(
        self,
        to_email: str,
        to_name: str,
        meeting_details: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Send a meeting confirmation email (templated).
        
        Args:
            to_email: Recipient email address
            to_name: Recipient name
            meeting_details: Dict with meeting info (title, start_time, end_time, etc.)
        
        Returns:
            Dict with success status and message ID
        """
        self._check_permission("send_confirmation")
        
        logger.info(f"Sending confirmation email to: {to_email}")
        
        # Use email agent to send confirmation
        result = self.email_agent.execute({
            "action": "send_confirmation",
            "to_email": to_email,
            "to_name": to_name,
            "meeting_details": meeting_details,
        })
        
        return result
    
    def send_email(
        self,
        to_email: str | List[str],
        subject: str,
        body: str,
        cc: List[str] | None = None,
        bcc: List[str] | None = None,
        attachments: List[str] | None = None,
    ) -> Dict[str, Any]:
        """
        Send a custom email (boss only).
        
        Args:
            to_email: Recipient email address(es)
            subject: Email subject
            body: Email body (plain text or HTML)
            cc: CC recipients (optional)
            bcc: BCC recipients (optional)
            attachments: List of attachment file paths (optional)
        
        Returns:
            Dict with success status and message ID
        """
        self._check_permission("send_email")
        
        logger.info(f"Sending email to: {to_email}")
        
        # Use email agent to send custom email
        result = self.email_agent.execute({
            "action": "send_email",
            "to_email": to_email,
            "subject": subject,
            "body": body,
            "cc": cc,
            "bcc": bcc,
            "attachments": attachments,
        })
        
        return result
    
    def read_emails(
        self,
        folder: str = "inbox",
        limit: int = 10,
        unread_only: bool = False,
    ) -> Dict[str, Any]:
        """
        Read emails from a folder (boss only).
        
        Args:
            folder: Email folder (default: "inbox")
            limit: Maximum number of emails to retrieve
            unread_only: If True, only return unread emails
        
        Returns:
            Dict with success status and list of emails
        """
        self._check_permission("read_emails")
        
        logger.info(f"Reading emails from folder: {folder}")
        
        # TODO: Implement read_emails in EmailAgent
        return {
            "success": True,
            "emails": [],
            "message": "Email reading not yet implemented in EmailAgent",
        }
    
    def get_tool_schema(self) -> Dict[str, Any]:
        """
        Get tool schema for LLM function calling.
        
        Returns schema with operations available for current access level.
        """
        available_ops = self.get_available_operations()
        
        properties = {}
        
        if "send_confirmation" in available_ops:
            properties["send_confirmation"] = {
                "type": "object",
                "description": "Send a meeting confirmation email using a template",
                "properties": {
                    "to_email": {"type": "string", "description": "Recipient email address"},
                    "to_name": {"type": "string", "description": "Recipient name"},
                    "meeting_details": {
                        "type": "object",
                        "description": "Meeting details (title, start_time, end_time, etc.)",
                    },
                },
                "required": ["to_email", "to_name", "meeting_details"],
            }
        
        if "send_email" in available_ops:
            properties["send_email"] = {
                "type": "object",
                "description": "Send a custom email",
                "properties": {
                    "to_email": {"type": "string", "description": "Recipient email address"},
                    "subject": {"type": "string", "description": "Email subject"},
                    "body": {"type": "string", "description": "Email body"},
                },
                "required": ["to_email", "subject", "body"],
            }
        
        if "read_emails" in available_ops:
            properties["read_emails"] = {
                "type": "object",
                "description": "Read emails from a folder",
                "properties": {
                    "folder": {"type": "string", "description": "Email folder", "default": "inbox"},
                    "limit": {"type": "integer", "description": "Max emails to retrieve", "default": 10},
                    "unread_only": {"type": "boolean", "description": "Only unread emails", "default": False},
                },
            }
        
        return {
            "name": "email",
            "description": "Email tool for sending and reading emails",
            "operations": properties,
        }



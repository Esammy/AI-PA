"""
Email Agent - Sends confirmation emails and notifications.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from django.core.mail import send_mail
from django.conf import settings
from django.template.loader import render_to_string

from .base_agent import BaseAgent

logger = logging.getLogger(__name__)


class EmailAgent(BaseAgent):
    """
    Email Agent handles sending emails.
    
    Functions:
    - Send meeting confirmation emails
    - Send calendar invites
    - Send follow-up emails
    """

    def execute(self, input_data: Dict[str, Any], context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        Send email.
        
        Args:
            input_data: {
                "action": "send_confirmation" | "send_invite",
                "to_email": "recipient@example.com",
                "contact_name": "...",
                "meeting_details": {
                    "start_time": "ISO datetime",
                    "end_time": "ISO datetime",
                    "title": "...",
                    "purpose": "...",
                },
            }
            context: Optional context
        
        Returns:
            {
                "success": bool,
                "message_id": "..." if sent,
                "error": str if failed,
            }
        """
        action = input_data.get("action", "send_confirmation")

        try:
            if action == "send_confirmation":
                return self._send_confirmation(input_data)
            elif action == "send_invite":
                return self._send_invite(input_data)
            else:
                return {
                    "success": False,
                    "error": f"Unknown action: {action}",
                }

        except Exception as e:
            logger.error(f"Email agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }

    def _send_confirmation(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Send meeting confirmation email."""
        to_email = input_data.get("to_email")
        contact_name = input_data.get("to_name") or input_data.get("contact_name", "Guest")
        meeting_details = input_data.get("meeting_details", {})

        if not to_email:
            return {
                "success": False,
                "error": "Recipient email is required",
            }

        # Format meeting details
        start_time = meeting_details.get("start_time", "")
        title = meeting_details.get("title", "Meeting")
        purpose = meeting_details.get("purpose", "")

        # Create email content
        subject = f"Meeting Confirmed: {title}"
        
        # Simple email body (in production, use templates)
        message = f"""Hello {contact_name},

Your meeting has been confirmed!

Meeting Details:
- Title: {title}
- Time: {start_time}
- Purpose: {purpose}

We look forward to meeting with you.

Best regards,
AI Assistant
"""

        # Check if email is configured
        if not hasattr(settings, 'EMAIL_HOST') or not settings.EMAIL_HOST:
            logger.warning("Email not configured. Skipping email send. Set EMAIL_HOST in settings to enable email.")
            return {
                "success": False,
                "error": "Email service not configured. Please configure EMAIL_HOST, EMAIL_PORT, and related settings in your Django settings.",
            }
        
        try:
            send_mail(
                subject=subject,
                message=message,
                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com'),
                recipient_list=[to_email],
                fail_silently=False,
            )

            self.log_execution(
                status="completed",
                input_data=input_data,
                output_data={"email_sent": True, "recipient": to_email},
            )

            return {
                "success": True,
                "message": "Confirmation email sent successfully",
                "recipient": to_email,
            }

        except Exception as e:
            logger.error(f"Failed to send email: {e}", exc_info=True)
            return {
                "success": False,
                "error": f"Failed to send email: {str(e)}",
            }

    def _send_invite(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Send calendar invite (future implementation)."""
        # Placeholder for calendar invite functionality
        return {
            "success": False,
            "error": "Calendar invite not yet implemented",
        }


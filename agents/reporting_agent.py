"""
Reporting Agent - Notifies boss of final outcomes.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from .base_agent import BaseAgent

logger = logging.getLogger(__name__)


class ReportingAgent(BaseAgent):
    """
    Reporting Agent notifies the boss of final outcomes.
    
    Only reports final decisions (meeting booked or not booked).
    Sends notifications via: WhatsApp, Slack, Telegram, Email, SMS
    """

    def execute(self, input_data: Dict[str, Any], context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        Send notification to boss.
        
        Args:
            input_data: {
                "final_outcome": {
                    "success": bool,
                    "status": "meeting_booked" | "meeting_not_booked",
                    "message": "...",
                    "meeting_details": {...},  # If successful
                    "contact_info": "...",
                    "error": "..."  # If failed
                },
                "channel": "whatsapp" | "slack" | "telegram" | "email" | "sms",
            }
            context: Optional context
        
        Returns:
            {
                "success": bool,
                "notification_sent": bool,
                "channel_used": "...",
                "error": str if failed,
            }
        """
        final_outcome = input_data.get("final_outcome", {})
        preferred_channel = input_data.get("channel")

        if not final_outcome:
            return {
                "success": False,
                "error": "final_outcome is required",
            }

        # Determine notification channel (priority order)
        channel = self._determine_channel(preferred_channel)

        # Format notification message
        message = self._format_notification(final_outcome)

        try:
            # Send notification via selected channel
            result = self._send_notification(channel, message, final_outcome)

            self.log_execution(
                status="completed" if result["success"] else "failed",
                input_data=input_data,
                output_data=result,
            )

            return result

        except Exception as e:
            logger.error(f"Reporting agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }

    def _determine_channel(self, preferred: str | None = None) -> str:
        """
        Determine which channel to use for notification.
        
        Priority: WhatsApp → Slack → Telegram → Email → SMS
        """
        # TODO: Get from user preferences
        # For now, use preferred or default to email
        if preferred:
            return preferred.lower()

        # Default to email for Phase 1
        return "email"

    def _format_notification(self, final_outcome: Dict[str, Any]) -> str:
        """Format notification message based on outcome."""
        success = final_outcome.get("success", False)
        contact_info = final_outcome.get("contact_info", "Unknown")
        
        if success:
            meeting_details = final_outcome.get("meeting_details", {})
            start_time = meeting_details.get("start_time", "TBD")
            purpose = meeting_details.get("purpose", "Meeting")
            
            return f"✅ Meeting booked: {contact_info} - {start_time} - {purpose}"
        else:
            error = final_outcome.get("error", "Unknown error")
            return f"❌ Meeting booking failed: {contact_info} - {error}"

    def _send_notification(self, channel: str, message: str, final_outcome: Dict[str, Any]) -> Dict[str, Any]:
        """
        Send notification via specified channel.
        
        Args:
            channel: Notification channel
            message: Formatted message
            final_outcome: Final outcome data
        
        Returns:
            Result dictionary
        """
        # Get boss contact info (from tenant or user preferences)
        boss_contact = self._get_boss_contact()

        if channel == "whatsapp":
            return self._send_whatsapp(boss_contact, message)
        elif channel == "slack":
            return self._send_slack(boss_contact, message)
        elif channel == "telegram":
            return self._send_telegram(boss_contact, message)
        elif channel == "email":
            return self._send_email_notification(boss_contact, message, final_outcome)
        elif channel == "sms":
            return self._send_sms(boss_contact, message)
        else:
            return {
                "success": False,
                "error": f"Unsupported channel: {channel}",
            }

    def _get_boss_contact(self) -> Dict[str, str]:
        """Get boss contact information."""
        # TODO: Get from user preferences or tenant settings
        # For now, use tenant primary contact email
        return {
            "email": self.tenant.primary_contact_email or "",
            "phone": "",  # TODO: Get from preferences
            "whatsapp": "",  # TODO: Get from preferences
            "slack_webhook": "",  # TODO: Get from preferences
            "telegram_chat_id": "",  # TODO: Get from preferences
        }

    def _send_whatsapp(self, boss_contact: Dict[str, str], message: str) -> Dict[str, Any]:
        """Send WhatsApp notification (Phase 1 - placeholder)."""
        # TODO: Implement Twilio WhatsApp API
        logger.info(f"Would send WhatsApp to {boss_contact.get('whatsapp')}: {message}")
        return {
            "success": True,
            "channel_used": "whatsapp",
            "notification_sent": True,
            "message": "WhatsApp notification sent (placeholder)",
        }

    def _send_slack(self, boss_contact: Dict[str, str], message: str) -> Dict[str, Any]:
        """Send Slack notification (Phase 1 - placeholder)."""
        # TODO: Implement Slack webhook/API
        logger.info(f"Would send Slack notification: {message}")
        return {
            "success": True,
            "channel_used": "slack",
            "notification_sent": True,
            "message": "Slack notification sent (placeholder)",
        }

    def _send_telegram(self, boss_contact: Dict[str, str], message: str) -> Dict[str, Any]:
        """Send Telegram notification (Phase 1 - placeholder)."""
        # TODO: Implement Telegram Bot API
        logger.info(f"Would send Telegram notification: {message}")
        return {
            "success": True,
            "channel_used": "telegram",
            "notification_sent": True,
            "message": "Telegram notification sent (placeholder)",
        }

    def _send_email_notification(self, boss_contact: Dict[str, str], message: str, final_outcome: Dict[str, Any]) -> Dict[str, Any]:
        """Send email notification to boss."""
        from django.core.mail import send_mail
        from django.conf import settings

        boss_email = boss_contact.get("email")
        if not boss_email:
            return {
                "success": False,
                "error": "Boss email not configured",
            }

        subject = "Meeting Booking Update"
        
        # Create detailed email body
        email_body = f"""{message}

Details:
{self._format_email_details(final_outcome)}

---
This is an automated notification from your AI Assistant.
"""

        try:
            send_mail(
                subject=subject,
                message=email_body,
                from_email=settings.DEFAULT_FROM_EMAIL or "noreply@example.com",
                recipient_list=[boss_email],
                fail_silently=False,
            )

            return {
                "success": True,
                "channel_used": "email",
                "notification_sent": True,
                "recipient": boss_email,
            }

        except Exception as e:
            logger.error(f"Failed to send email notification: {e}", exc_info=True)
            return {
                "success": False,
                "error": f"Failed to send email: {str(e)}",
            }

    def _send_sms(self, boss_contact: Dict[str, str], message: str) -> Dict[str, Any]:
        """Send SMS notification (Phase 1 - placeholder)."""
        # TODO: Implement Twilio SMS
        logger.info(f"Would send SMS to {boss_contact.get('phone')}: {message}")
        return {
            "success": True,
            "channel_used": "sms",
            "notification_sent": True,
            "message": "SMS notification sent (placeholder)",
        }

    def _format_email_details(self, final_outcome: Dict[str, Any]) -> str:
        """Format detailed information for email."""
        if final_outcome.get("success"):
            meeting_details = final_outcome.get("meeting_details", {})
            return f"""
Contact: {final_outcome.get('contact_info', 'Unknown')}
Meeting Time: {meeting_details.get('start_time', 'TBD')}
Purpose: {meeting_details.get('purpose', 'N/A')}
Event ID: {meeting_details.get('event_id', 'N/A')}
"""
        else:
            return f"""
Contact: {final_outcome.get('contact_info', 'Unknown')}
Error: {final_outcome.get('error', 'Unknown error')}
"""


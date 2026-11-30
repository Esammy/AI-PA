"""
Message Agent - Sends emails and messages.

Handles:
1. Standalone email requests
2. Post-booking invitations (automatic when booking succeeds)
3. Update notifications (automatic when meeting updated)
4. Cancellation notices (automatic when meeting deleted)
"""
from __future__ import annotations

import json
import logging
import re
from typing import Dict, Any, List

from llm.factory import LLMProviderFactory
from .state import BossChatState, add_error_to_state, add_tool_result
from .monitoring import track_agent_execution, log_tool_execution

logger = logging.getLogger(__name__)


def _normalize_emails(value) -> List[str]:
    """Coerce LLM output to a de-duplicated list of valid email addresses."""
    from core.input_validation import InputValidationError, validate_email
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    cleaned = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            continue
        try:
            cleaned.append(validate_email(item.strip()))
        except InputValidationError:
            logger.warning(f"Dropping invalid email address from LLM output: {item!r}")
    return list(dict.fromkeys(cleaned))


class MessageAgent:
    """
    Message Agent for sending emails and messages.
    
    Responsibilities:
    - Send standalone emails (user explicitly requests)
    - Send post-booking invitations (if booking succeeded)
    - Send update notifications (if meeting updated)
    - Send cancellation notices (if meeting deleted)
    """
    
    def __init__(self, tenant):
        """
        Initialize message agent.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
        self.email_tool = None  # Will be initialized lazily
        self.whatsapp_tool = None  # Will be initialized lazily
    
    def _get_email_tool(self):
        """Lazy initialization of EmailTool."""
        if self.email_tool is None:
            from tools.email_tool import EmailTool
            from tools.base_tool import BaseTool
            self.email_tool = EmailTool(tenant=self.tenant, access_level=BaseTool.ACCESS_BOSS)
        return self.email_tool
    
    def _get_whatsapp_tool(self):
        """Lazy initialization of WhatsAppTool."""
        if self.whatsapp_tool is None:
            try:
                from tools.whatsapp_tool import WhatsAppTool
                from tools.base_tool import BaseTool
                self.whatsapp_tool = WhatsAppTool(tenant=self.tenant, access_level=BaseTool.ACCESS_BOSS)
            except ImportError:
                logger.warning("WhatsAppTool not available")
                self.whatsapp_tool = None
        return self.whatsapp_tool
    
    def run(self, state: BossChatState) -> BossChatState:
        """
        Execute message agent.
        
        Args:
            state: Current state
        
        Returns:
            Updated state with message output
        """
        user_message = state.get("user_message", "")
        calendar_output = state.get("agent_outputs", {}).get("calendar_meeting", {})
        
        logger.info("Message agent processing")
        
        # Get metrics from state if available
        metrics = state.get("metadata", {}).get("metrics")
        
        try:
            # Track execution time
            if metrics:
                exec_context = track_agent_execution(metrics, "message_agent", state)
            else:
                from contextlib import nullcontext
                exec_context = nullcontext()
            
            with exec_context:
                # Determine message type
                message_type = self._determine_message_type(calendar_output, user_message)
                
                # Execute based on message type
                if message_type == "invitation":
                    result = self._send_invitation(calendar_output, state)
                elif message_type == "update_notification":
                    result = self._send_update_notification(calendar_output, state)
                elif message_type == "cancellation_notification":
                    result = self._send_cancellation_notification(calendar_output, state)
                else:  # standalone_email
                    result = self._send_standalone_email(user_message, state)
                
                # Update state
                state["agent_outputs"]["message"] = result
                
                # Add tool result
                if result.get("status") == "sent":
                    state = add_tool_result(state, "email", result)
                    # Log tool execution
                    if metrics:
                        log_tool_execution(metrics, "message_agent", "EmailTool", message_type, True)
                else:
                    # Log failed tool execution
                    if metrics:
                        log_tool_execution(metrics, "message_agent", "EmailTool", message_type, False, error=result.get("error"))
                
                logger.info(f"Message agent completed: type={message_type}, status={result.get('status')}")
            
            return state
        
        except Exception as e:
            logger.error(f"Message agent error: {e}", exc_info=True)
            if metrics:
                metrics.log_error("message_agent", "execution_error", str(e), {"exception": e})
            state = add_error_to_state(state, "message_agent", str(e), "execution_error")
            state["agent_outputs"]["message"] = {
                "status": "failed",
                "error": str(e),
            }
            return state
    
    def _determine_message_type(
        self,
        calendar_output: Dict[str, Any],
        user_message: str,
    ) -> str:
        """
        Determine what type of message to send.
        
        Args:
            calendar_output: Output from calendar_meeting_agent
            user_message: User's message
        
        Returns:
            Message type: "invitation", "update_notification", "cancellation_notification", "standalone_email"
        """
        # Check if this is a post-booking/update/delete notification
        if calendar_output.get("needs_invitation"):
            return "invitation"
        elif calendar_output.get("needs_update_notification"):
            return "update_notification"
        elif calendar_output.get("needs_cancellation_notification"):
            return "cancellation_notification"
        else:
            # Standalone email request
            return "standalone_email"
    
    def _send_invitation(
        self,
        calendar_output: Dict[str, Any],
        state: BossChatState,
    ) -> Dict[str, Any]:
        """
        Send meeting invitation after successful booking.
        
        Args:
            calendar_output: Output from calendar_meeting_agent
            state: Current state
        
        Returns:
            Result dict
        """
        try:
            attendee_emails = calendar_output.get("attendee_emails", [])
            if not attendee_emails:
                return {
                    "status": "skipped",
                    "type": "invitation",
                    "message": "No attendees to invite",
                }
            
            email_tool = self._get_email_tool()
            
            # Prepare meeting details for confirmation email
            meeting_details = {
                "title": calendar_output.get("title", "Meeting"),
                "start_time": calendar_output.get("start_time", ""),
                "start_time_iso": calendar_output.get("start_time_iso", ""),
                "end_time_iso": calendar_output.get("end_time_iso", ""),
                "meet_link": calendar_output.get("meet_link", ""),
            }
            
            # Send invitations to all attendees
            sent_count = 0
            failed_emails = []
            
            for email in attendee_emails:
                try:
                    # Extract name from email if available
                    name = email.split("@")[0].replace(".", " ").title()
                    
                    result = email_tool.send_confirmation(
                        to_email=email,
                        to_name=name,
                        meeting_details=meeting_details,
                    )
                    
                    if result.get("success"):
                        sent_count += 1
                        logger.info(f"✅ Sent invitation to {email}")
                    else:
                        failed_emails.append(email)
                        logger.warning(f"❌ Failed to send invitation to {email}: {result.get('error')}")
                except Exception as e:
                    failed_emails.append(email)
                    logger.error(f"Error sending invitation to {email}: {e}", exc_info=True)
            
            if sent_count > 0:
                return {
                    "status": "sent" if len(failed_emails) == 0 else "partial",
                    "type": "invitation",
                    "sent_count": sent_count,
                    "total_count": len(attendee_emails),
                    "failed_emails": failed_emails,
                    "message": f"Sent invitations to {sent_count}/{len(attendee_emails)} attendees",
                }
            else:
                return {
                    "status": "failed",
                    "type": "invitation",
                    "error": f"Failed to send invitations to all attendees: {failed_emails}",
                    "failed_emails": failed_emails,
                }
        except Exception as e:
            logger.error(f"Failed to send invitations: {e}", exc_info=True)
            return {
                "status": "failed",
                "type": "invitation",
                "error": f"Failed to send invitations: {str(e)}",
            }
    
    def _send_update_notification(
        self,
        calendar_output: Dict[str, Any],
        state: BossChatState,
    ) -> Dict[str, Any]:
        """
        Send update notification after meeting update.
        
        Args:
            calendar_output: Output from calendar_meeting_agent
            state: Current state
        
        Returns:
            Result dict
        """
        try:
            attendee_emails = calendar_output.get("attendee_emails", [])
            if not attendee_emails:
                return {
                    "status": "skipped",
                    "type": "update_notification",
                    "message": "No attendees to notify",
                }
            
            email_tool = self._get_email_tool()
            event_id = calendar_output.get("event_id")
            
            # Compose update notification email
            subject = f"Meeting Updated: {calendar_output.get('title', 'Meeting')}"
            body = f"""Hello,

This is to inform you that a meeting has been updated:

Event: {calendar_output.get('title', 'Meeting')}
Event ID: {event_id}

Please check your calendar for the updated details.

Best regards,
{self.tenant.name or 'AI Assistant'}"""
            
            # Send notifications to all attendees
            sent_count = 0
            failed_emails = []
            
            for email in attendee_emails:
                try:
                    result = email_tool.send_email(
                        to_email=email,
                        subject=subject,
                        body=body,
                    )
                    
                    if result.get("success"):
                        sent_count += 1
                        logger.info(f"✅ Sent update notification to {email}")
                    else:
                        failed_emails.append(email)
                        logger.warning(f"❌ Failed to send update notification to {email}: {result.get('error')}")
                except Exception as e:
                    failed_emails.append(email)
                    logger.error(f"Error sending update notification to {email}: {e}", exc_info=True)
            
            if sent_count > 0:
                return {
                    "status": "sent" if len(failed_emails) == 0 else "partial",
                    "type": "update_notification",
                    "sent_count": sent_count,
                    "total_count": len(attendee_emails),
                    "failed_emails": failed_emails,
                    "message": f"Sent update notifications to {sent_count}/{len(attendee_emails)} attendees",
                }
            else:
                return {
                    "status": "failed",
                    "type": "update_notification",
                    "error": f"Failed to send update notifications to all attendees: {failed_emails}",
                    "failed_emails": failed_emails,
                }
        except Exception as e:
            logger.error(f"Failed to send update notifications: {e}", exc_info=True)
            return {
                "status": "failed",
                "type": "update_notification",
                "error": f"Failed to send update notifications: {str(e)}",
            }
    
    def _send_cancellation_notification(
        self,
        calendar_output: Dict[str, Any],
        state: BossChatState,
    ) -> Dict[str, Any]:
        """
        Send cancellation notice after meeting delete.
        
        Args:
            calendar_output: Output from calendar_meeting_agent
            state: Current state
        
        Returns:
            Result dict
        """
        try:
            attendee_emails = calendar_output.get("attendee_emails", [])
            if not attendee_emails:
                return {
                    "status": "skipped",
                    "type": "cancellation_notification",
                    "message": "No attendees to notify",
                }
            
            email_tool = self._get_email_tool()
            event_id = calendar_output.get("event_id")
            
            # Compose cancellation email
            subject = "Meeting Cancelled"
            body = f"""Hello,

This is to inform you that a meeting has been cancelled:

Event ID: {event_id}

If you have any questions, please contact us.

Best regards,
{self.tenant.name or 'AI Assistant'}"""
            
            # Send cancellation notices to all attendees
            sent_count = 0
            failed_emails = []
            
            for email in attendee_emails:
                try:
                    result = email_tool.send_email(
                        to_email=email,
                        subject=subject,
                        body=body,
                    )
                    
                    if result.get("success"):
                        sent_count += 1
                        logger.info(f"✅ Sent cancellation notice to {email}")
                    else:
                        failed_emails.append(email)
                        logger.warning(f"❌ Failed to send cancellation notice to {email}: {result.get('error')}")
                except Exception as e:
                    failed_emails.append(email)
                    logger.error(f"Error sending cancellation notice to {email}: {e}", exc_info=True)
            
            if sent_count > 0:
                return {
                    "status": "sent" if len(failed_emails) == 0 else "partial",
                    "type": "cancellation_notification",
                    "sent_count": sent_count,
                    "total_count": len(attendee_emails),
                    "failed_emails": failed_emails,
                    "message": f"Sent cancellation notices to {sent_count}/{len(attendee_emails)} attendees",
                }
            else:
                return {
                    "status": "failed",
                    "type": "cancellation_notification",
                    "error": f"Failed to send cancellation notices to all attendees: {failed_emails}",
                    "failed_emails": failed_emails,
                }
        except Exception as e:
            logger.error(f"Failed to send cancellation notices: {e}", exc_info=True)
            return {
                "status": "failed",
                "type": "cancellation_notification",
                "error": f"Failed to send cancellation notices: {str(e)}",
            }
    
    def _send_standalone_email(
        self,
        user_message: str,
        state: BossChatState,
    ) -> Dict[str, Any]:
        """
        Send standalone email (user explicitly requested).
        
        Args:
            user_message: User's message
            state: Current state
        
        Returns:
            Result dict
        """
        try:
            # Extract email details from user message using LLM
            extracted = self._extract_email_data(user_message, state)
            # LLM output may give a bare string (iterated char by char), null,
            # or invalid addresses; normalize and validate before sending.
            extracted["recipients"] = _normalize_emails(extracted.get("recipients"))
            extracted["cc"] = _normalize_emails(extracted.get("cc"))
            extracted["bcc"] = _normalize_emails(extracted.get("bcc"))
            
            if not extracted.get("recipients"):
                return {
                    "status": "failed",
                    "type": "custom",
                    "error": "Could not extract recipient email addresses. Please specify who to send the email to.",
                }
            
            if not extracted.get("subject"):
                return {
                    "status": "failed",
                    "type": "custom",
                    "error": "Could not extract email subject. Please specify what the email is about.",
                }
            
            email_tool = self._get_email_tool()
            
            # Send email to all recipients
            recipients = extracted["recipients"]
            subject = extracted["subject"]
            body = extracted.get("body", "")
            cc = extracted.get("cc", [])
            bcc = extracted.get("bcc", [])
            
            sent_count = 0
            failed_emails = []
            
            for index, email in enumerate(recipients):
                try:
                    result = email_tool.send_email(
                        to_email=email,
                        subject=subject,
                        body=body,
                        cc=(cc or None) if index == 0 else None,  # Only CC on first email
                        bcc=(bcc or None) if index == 0 else None,  # Only BCC on first email
                    )
                    
                    if result.get("success"):
                        sent_count += 1
                        logger.info(f"✅ Sent email to {email}")
                    else:
                        failed_emails.append(email)
                        logger.warning(f"❌ Failed to send email to {email}: {result.get('error')}")
                except Exception as e:
                    failed_emails.append(email)
                    logger.error(f"Error sending email to {email}: {e}", exc_info=True)
            
            if sent_count > 0:
                return {
                    "status": "sent" if len(failed_emails) == 0 else "partial",
                    "type": "custom",
                    "sent_count": sent_count,
                    "total_count": len(recipients),
                    "failed_emails": failed_emails,
                    "subject": subject,
                    "message": f"Sent email to {sent_count}/{len(recipients)} recipients",
                }
            else:
                return {
                    "status": "failed",
                    "type": "custom",
                    "error": f"Failed to send email to all recipients: {failed_emails}",
                    "failed_emails": failed_emails,
                }
        except Exception as e:
            logger.error(f"Failed to send standalone email: {e}", exc_info=True)
            return {
                "status": "failed",
                "type": "custom",
                "error": f"Failed to send email: {str(e)}",
            }
    
    def _extract_email_data(self, user_message: str, state: BossChatState) -> Dict[str, Any]:
        """Extract email details from user message."""
        conversation_history = state.get("conversation_history", [])
        
        # Build conversation context
        messages = []
        for msg in conversation_history[-10:]:  # Last 10 for context
            messages.append(f"{msg.get('role', 'user').title()}: {msg.get('content', '')}")
        messages.append(f"User: {user_message}")
        
        context = "\n".join(messages)
        
        system_prompt = f"""You are a data extraction assistant for email composition.

Extract email details from the user's message.

Return ONLY valid JSON with these fields:
{{
  "recipients": ["List of email addresses to send to"] or [],
  "subject": "Email subject line or null",
  "body": "Email body text or null",
  "cc": ["List of CC email addresses"] or [],
  "bcc": ["List of BCC email addresses"] or []
}}

CRITICAL RULES:
1. Extract ALL email addresses mentioned (look for patterns like "email@domain.com" or "name (email@domain.com)")
2. Extract subject from the message (what the email is about)
3. Extract body from the message (what to say in the email)
4. If body is not provided, generate a brief professional email body based on the subject
5. Be generous with email extraction - look for email patterns in the text

Respond with ONLY the JSON object, no markdown, no explanation."""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"Conversation:\n{context}\n\nExtract email data:",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.1,
            )
            
            content = response.content.strip()
            if content.startswith("```"):
                content = re.sub(r"```(?:json)?\n?", "", content).strip()
                content = re.sub(r"```\s*$", "", content).strip()
            
            extracted = json.loads(content)
            extracted.setdefault("recipients", [])
            extracted.setdefault("cc", [])
            extracted.setdefault("bcc", [])
            
            # If no body provided, generate a brief one
            if not extracted.get("body") and extracted.get("subject"):
                extracted["body"] = f"Hello,\n\n{extracted['subject']}\n\nBest regards,\n{self.tenant.name or 'AI Assistant'}"
            
            return extracted
        except Exception as e:
            logger.error(f"Failed to extract email data: {e}", exc_info=True)
            return {
                "recipients": [],
                "subject": None,
                "body": "",
                "cc": [],
                "bcc": [],
            }



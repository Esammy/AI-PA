"""
Email Agent - Sends confirmation emails and notifications.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from django.core.mail import send_mail, EmailMultiAlternatives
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
    
    ✅ Phase 4: Now supports Gmail API with automatic fallback to Django email.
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

    def _has_gmail_connection(self) -> bool:
        """
        ✅ Phase 4: Check if Gmail API is connected for this tenant.
        
        Returns:
            True if Gmail connection exists and is active
        """
        try:
            from tenancy.models import ServiceConnection
            
            # Debug: List all connections for this tenant
            all_conns = ServiceConnection.objects.for_tenant(self.tenant).all()
            logger.debug(
                f"📋 All service connections for tenant {self.tenant.id}: "
                f"{[(c.service_type, c.is_active, c.service_account_id) for c in all_conns]}"
            )
            
            # Check for Gmail connection
            conn = ServiceConnection.objects.for_tenant(self.tenant).filter(
                service_type=ServiceConnection.SERVICE_GOOGLE_EMAIL,
                is_active=True,
            ).first()
            
            if conn:
                logger.info(
                    f"✅ Gmail connection found for tenant {self.tenant.id}: "
                    f"account={conn.service_account_id}, "
                    f"connected_at={conn.connected_at}"
                )
                return True
            else:
                # Check if connection exists but is inactive
                inactive_conn = ServiceConnection.objects.for_tenant(self.tenant).filter(
                    service_type=ServiceConnection.SERVICE_GOOGLE_EMAIL,
                ).first()
                
                if inactive_conn:
                    logger.warning(
                        f"⚠️ Gmail connection exists for tenant {self.tenant.id} but is inactive "
                        f"(is_active={inactive_conn.is_active}, "
                        f"connected_at={inactive_conn.connected_at})"
                    )
                else:
                    logger.warning(
                        f"❌ No Gmail connection found for tenant {self.tenant.id}. "
                        f"Please re-authorize Google Calendar to get Gmail access."
                    )
                
                return False
        except Exception as e:
            logger.error(f"❌ Error checking Gmail connection: {e}", exc_info=True)
            return False

    def _get_gmail_service(self):
        """
        ✅ Phase 4: Get Gmail API service for this tenant.
        
        Returns:
            Gmail API service
        
        Raises:
            Exception: If Gmail not connected or service unavailable
        """
        from tenancy.models import ServiceConnection
        from services.google_oauth import GoogleOAuthService
        
        # Get Gmail connection
        conn = ServiceConnection.objects.for_tenant(self.tenant).filter(
            service_type=ServiceConnection.SERVICE_GOOGLE_EMAIL,
            is_active=True,
        ).first()
        
        if not conn:
            raise Exception("Gmail not connected for this tenant")
        
        # Get Gmail service
        try:
            oauth_service = GoogleOAuthService()
            gmail_service = oauth_service.get_gmail_service(conn)
            logger.debug(f"✅ Gmail service obtained for tenant {self.tenant.id}")
            return gmail_service
        except Exception as e:
            logger.error(f"Failed to get Gmail service: {e}", exc_info=True)
            raise Exception(f"Failed to initialize Gmail API service: {str(e)}") from e

    def _send_via_gmail_api(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        ✅ Phase 4: Send confirmation email via Gmail API.
        
        Args:
            input_data: Email data (to_email, to_name, meeting_details)
        
        Returns:
            Result dict with success status and message ID
        
        Raises:
            Exception: If Gmail API fails (triggers fallback)
        """
        to_email = input_data.get("to_email")
        contact_name = input_data.get("to_name") or input_data.get("contact_name", "Guest")
        meeting_details = input_data.get("meeting_details", {})
        
        if not to_email:
            raise ValueError("Recipient email is required")
        
        try:
            # Get Gmail service
            gmail_service = self._get_gmail_service()
            
            # Create email message
            from email.mime.text import MIMEText
            from email.mime.multipart import MIMEMultipart
            from email.mime.base import MIMEBase
            from email import encoders
            import base64
            
            # ✅ Phase 5: Use 'mixed' multipart to support attachments
            message = MIMEMultipart('mixed')
            message['to'] = to_email
            message['from'] = self.tenant.primary_contact_email or getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com')
            message['subject'] = f"✅ Meeting Confirmed: {meeting_details.get('title', 'Meeting')}"
            
            # Create alternative part for text/html
            alternative = MIMEMultipart('alternative')
            
            # Create plain text and HTML parts
            plain_text = self._create_plain_text_email(contact_name, meeting_details)
            html_content = self._create_html_email(contact_name, meeting_details)
            
            # Attach both versions to alternative part
            text_part = MIMEText(plain_text, 'plain', 'utf-8')
            html_part = MIMEText(html_content, 'html', 'utf-8')
            
            alternative.attach(text_part)
            alternative.attach(html_part)
            
            # Attach alternative part to main message
            message.attach(alternative)
            
            # ✅ Phase 5: Add .ics calendar invite attachment
            ics_content = self._create_ics_attachment(meeting_details)
            if ics_content:
                ics_part = MIMEBase('text', 'calendar')
                ics_part.set_param('method', 'REQUEST')
                ics_part.set_param('charset', 'UTF-8')
                ics_part.set_param('name', 'meeting.ics')
                ics_part.set_payload(ics_content.encode('utf-8'))
                encoders.encode_base64(ics_part)
                ics_part.add_header('Content-Disposition', 'attachment', filename='meeting.ics')
                ics_part.add_header('Content-Class', 'urn:content-classes:calendarmessage')
                message.attach(ics_part)
                logger.info("✅ Added .ics calendar invite to Gmail API email")
            
            # Encode message (Gmail API requires base64url encoding)
            raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode('utf-8')
            
            # Send via Gmail API
            sent_message = gmail_service.users().messages().send(
                userId='me',
                body={'raw': raw_message}
            ).execute()
            
            message_id = sent_message.get('id')
            
            logger.info(f"✅ Email sent via Gmail API: {message_id} to {to_email}")
            
            self.log_execution(
                status="completed",
                input_data=input_data,
                output_data={
                    "email_sent": True,
                    "recipient": to_email,
                    "method": "gmail_api",
                    "message_id": message_id,
                    "format": "html+plain_text",
                    "ics_attached": bool(ics_content),
                },
            )
            
            return {
                "success": True,
                "message": "Confirmation email sent via Gmail",
                "message_id": message_id,
                "recipient": to_email,
                "method": "gmail_api",
            }
            
        except Exception as e:
            logger.error(f"Failed to send via Gmail API: {e}", exc_info=True)
            raise  # Re-raise to trigger fallback

    def _send_via_django_email(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        ✅ Phase 4: Send confirmation email via Django email backend (fallback).
        
        Args:
            input_data: Email data (to_email, to_name, meeting_details)
        
        Returns:
            Result dict with success status
        """
        to_email = input_data.get("to_email")
        contact_name = input_data.get("to_name") or input_data.get("contact_name", "Guest")
        meeting_details = input_data.get("meeting_details", {})

        if not to_email:
            return {
                "success": False,
                "error": "Recipient email is required",
            }

        # Format subject
        title = meeting_details.get("title", "Meeting")
        subject = f"✅ Meeting Confirmed: {title}"
        
        # Create both HTML and plain text versions
        html_content = self._create_html_email(contact_name, meeting_details)
        plain_text = self._create_plain_text_email(contact_name, meeting_details)

        # Check if email is configured
        if not hasattr(settings, 'EMAIL_HOST') or not settings.EMAIL_HOST:
            logger.warning("Email not configured. Skipping email send. Set EMAIL_HOST in settings to enable email.")
            return {
                "success": False,
                "error": "Email service not configured. Please configure EMAIL_HOST, EMAIL_PORT, and related settings in your Django settings.",
            }
        
        try:
            # Use EmailMultiAlternatives for HTML support
            email = EmailMultiAlternatives(
                subject=subject,
                body=plain_text,  # Plain text version (fallback)
                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com'),
                to=[to_email],
            )
            
            # Attach HTML version
            email.attach_alternative(html_content, "text/html")
            
            # ✅ Phase 5: Add .ics calendar invite attachment
            ics_content = self._create_ics_attachment(meeting_details)
            if ics_content:
                email.attach('meeting.ics', ics_content, 'text/calendar; method=REQUEST; charset=UTF-8')
                logger.info("✅ Added .ics calendar invite to Django email")
            
            # Send email
            email.send(fail_silently=False)

            logger.info(f"✅ Email sent via Django backend to {to_email}")

            self.log_execution(
                status="completed",
                input_data=input_data,
                output_data={
                    "email_sent": True,
                    "recipient": to_email,
                    "method": "django_email",
                    "format": "html+plain_text",
                    "ics_attached": bool(ics_content) if 'ics_content' in locals() else False,
                },
            )

            return {
                "success": True,
                "message": "Confirmation email sent via Django",
                "recipient": to_email,
                "method": "django_email",
            }

        except Exception as e:
            logger.error(f"Failed to send email via Django: {e}", exc_info=True)
            return {
                "success": False,
                "error": f"Failed to send email: {str(e)}",
            }

    def _send_confirmation(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        ✅ Phase 4: Send meeting confirmation email.
        
        Tries Gmail API first, falls back to Django email if Gmail unavailable.
        
        Args:
            input_data: Email data (to_email, to_name, meeting_details)
        
        Returns:
            Result dict with success status
        """
        # Try Gmail API first
        has_gmail = self._has_gmail_connection()
        logger.info(f"📧 Email send request - Gmail connection check: {has_gmail}")
        
        if has_gmail:
            try:
                logger.info("🚀 Attempting to send via Gmail API...")
                result = self._send_via_gmail_api(input_data)
                logger.info(f"✅ Successfully sent via Gmail API: {result.get('message_id', 'N/A')}")
                return result
            except Exception as e:
                logger.warning(f"⚠️ Gmail API failed, falling back to Django email: {e}", exc_info=True)
                # Continue to fallback
        else:
            logger.info("ℹ️ Gmail not connected, using Django email backend")
        
        # Fallback to Django email
        logger.info("📧 Sending via Django email backend...")
        return self._send_via_django_email(input_data)

    def _create_ics_attachment(self, meeting_details: Dict[str, Any]) -> str:
        """
        ✅ Phase 5: Create iCalendar (.ics) file content for calendar invite.
        
        Args:
            meeting_details: Meeting details dict
        
        Returns:
            iCalendar format string (empty string if error)
        """
        try:
            from datetime import datetime, timezone
            import uuid
            import pytz
            
            # Parse times (they're in ISO format)
            start_time_str = meeting_details.get('start_time', '')
            end_time_str = meeting_details.get('end_time', '')
            
            if not start_time_str or not end_time_str:
                logger.warning("Missing start_time or end_time for .ics attachment")
                return ""
            
            # Parse ISO datetime strings (handle both with and without timezone)
            try:
                if start_time_str.endswith('Z'):
                    start_time = datetime.fromisoformat(start_time_str.replace('Z', '+00:00'))
                else:
                    start_time = datetime.fromisoformat(start_time_str.replace('+00:00', '').replace('Z', ''))
                    if '+' not in start_time_str and 'Z' not in start_time_str:
                        # Assume UTC if no timezone
                        from django.utils import timezone as dt_timezone
                        start_time = dt_timezone.make_aware(start_time, pytz.UTC)
                
                if end_time_str.endswith('Z'):
                    end_time = datetime.fromisoformat(end_time_str.replace('Z', '+00:00'))
                else:
                    end_time = datetime.fromisoformat(end_time_str.replace('+00:00', '').replace('Z', ''))
                    if '+' not in end_time_str and 'Z' not in end_time_str:
                        from django.utils import timezone as dt_timezone
                        end_time = dt_timezone.make_aware(end_time, pytz.UTC)
            except Exception as e:
                logger.error(f"Failed to parse meeting times for .ics: {e}")
                return ""
            
            # Ensure times are timezone-aware and in UTC
            from django.utils import timezone as dt_timezone
            utc_tz = pytz.UTC
            
            if dt_timezone.is_naive(start_time):
                start_time = dt_timezone.make_aware(start_time, utc_tz)
            else:
                start_time = start_time.astimezone(utc_tz)
            
            if dt_timezone.is_naive(end_time):
                end_time = dt_timezone.make_aware(end_time, utc_tz)
            else:
                end_time = end_time.astimezone(utc_tz)
            
            # Format for iCal (UTC with Z suffix)
            start_ical = start_time.strftime('%Y%m%dT%H%M%SZ')
            end_ical = end_time.strftime('%Y%m%dT%H%M%SZ')
            dtstamp = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
            
            # Get details
            title = meeting_details.get('title', 'Meeting')
            purpose = meeting_details.get('purpose', '')
            meet_link = meeting_details.get('meet_link', '')
            google_event_id = meeting_details.get('google_event_id', str(uuid.uuid4()))
            contact_email = meeting_details.get('contact_email', '')
            contact_name = meeting_details.get('contact_name', 'Guest')
            
            # Tenant info
            organizer_email = self.tenant.primary_contact_email or getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com')
            organizer_name = self.tenant.name or 'AI Assistant'
            
            # Escape special characters for iCal (CRLF, commas, semicolons, backslashes)
            def escape_ical(text: str) -> str:
                if not text:
                    return ''
                return (text
                       .replace('\\', '\\\\')
                       .replace(',', '\\,')
                       .replace(';', '\\;')
                       .replace('\n', '\\n')
                       .replace('\r', ''))
            
            # Create iCal content
            # Build description text (avoid backslash in f-string)
            if purpose:
                description_text = f"{title}\n\nPurpose: {purpose}"
            else:
                description_text = title
            
            ics_content = f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//{organizer_name}//Meeting Scheduler//EN
METHOD:REQUEST
CALSCALE:GREGORIAN
BEGIN:VEVENT
UID:{google_event_id}@{self.tenant.slug or 'ai-assistant'}.com
DTSTAMP:{dtstamp}
DTSTART:{start_ical}
DTEND:{end_ical}
SUMMARY:{escape_ical(title)}
DESCRIPTION:{escape_ical(description_text)}
ORGANIZER;CN={escape_ical(organizer_name)}:MAILTO:{organizer_email}
"""
            
            # Add attendee if email provided
            if contact_email:
                ics_content += f"ATTENDEE;CN={escape_ical(contact_name)};RSVP=TRUE:MAILTO:{contact_email}\n"
            
            # Add location (Google Meet link if available)
            if meet_link:
                ics_content += f"LOCATION:{escape_ical(meet_link)}\n"
                ics_content += f"X-GOOGLE-CONFERENCE:{meet_link}\n"
            
            # Add description with Meet link (if not already set above)
            if meet_link:
                # Build description with Meet link (avoid backslash in f-string)
                meet_description = f"{title}"
                if purpose:
                    meet_description += f"\n\nPurpose: {purpose}"
                meet_description += f"\n\nJoin Google Meet: {meet_link}"
                # Update DESCRIPTION line (replace the existing one)
                ics_content = ics_content.replace(
                    f"DESCRIPTION:{escape_ical(description_text)}",
                    f"DESCRIPTION:{escape_ical(meet_description)}"
                )
            
            # Add status and sequence
            ics_content += """STATUS:CONFIRMED
SEQUENCE:0
TRANSP:OPAQUE
END:VEVENT
END:VCALENDAR
"""
            
            logger.debug(f"✅ Created .ics attachment for meeting: {title}")
            return ics_content
            
        except Exception as e:
            logger.error(f"Failed to create .ics attachment: {e}", exc_info=True)
            return ""

    def _send_invite(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Send calendar invite (future implementation)."""
        # Placeholder for calendar invite functionality
        return {
            "success": False,
            "error": "Calendar invite not yet implemented",
        }

    def _create_html_email(
        self, 
        contact_name: str, 
        meeting_details: Dict[str, Any]
    ) -> str:
        """
        ✅ Phase 3: Create beautiful HTML email template with Google Meet link.
        
        Args:
            contact_name: Recipient's name
            meeting_details: Meeting details dict
        
        Returns:
            HTML email content
        """
        # Escape everything interpolated into the HTML: contact_name, title
        # and purpose can come from anonymous public-chat users, and this
        # email is sent from the tenant's own mailbox (phishing vector).
        import html as html_lib

        def _esc(value):
            return html_lib.escape(str(value or ''), quote=True)

        def _safe_url(value):
            value = str(value or '')
            return html_lib.escape(value, quote=True) if value.startswith('https://') else None

        contact_name = _esc(contact_name)
        title = _esc(meeting_details.get('title', 'Meeting'))
        purpose = _esc(meeting_details.get('purpose', ''))
        start_time = _esc(meeting_details.get('formatted_start_time', meeting_details.get('start_time', '')))
        end_time = _esc(meeting_details.get('formatted_end_time', meeting_details.get('end_time', '')))
        meet_link = _safe_url(meeting_details.get('meet_link'))
        calendar_link = _safe_url(meeting_details.get('calendar_link'))
        
        # Tenant branding
        tenant_name = self.tenant.name or "AI Assistant"
        
        html = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Meeting Confirmation</title>
    <style>
        body {{
            margin: 0;
            padding: 0;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            line-height: 1.6;
            color: #333333;
            background-color: #f4f4f4;
        }}
        .email-container {{
            max-width: 600px;
            margin: 20px auto;
            background-color: #ffffff;
            border-radius: 8px;
            overflow: hidden;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
        }}
        .header {{
            background: linear-gradient(135deg, #4285f4 0%, #34a853 100%);
            color: #ffffff;
            padding: 30px 20px;
            text-align: center;
        }}
        .header h1 {{
            margin: 0;
            font-size: 28px;
            font-weight: 600;
        }}
        .header .icon {{
            font-size: 48px;
            margin-bottom: 10px;
        }}
        .content {{
            padding: 30px 20px;
        }}
        .greeting {{
            font-size: 18px;
            color: #333333;
            margin-bottom: 20px;
        }}
        .meeting-details {{
            background-color: #f8f9fa;
            border-left: 4px solid #4285f4;
            padding: 20px;
            margin: 20px 0;
            border-radius: 4px;
        }}
        .meeting-details h2 {{
            margin: 0 0 15px 0;
            font-size: 20px;
            color: #1a73e8;
        }}
        .detail-row {{
            margin: 10px 0;
            display: flex;
            align-items: flex-start;
        }}
        .detail-label {{
            font-weight: 600;
            color: #5f6368;
            min-width: 100px;
        }}
        .detail-value {{
            color: #333333;
            flex: 1;
        }}
        .button-container {{
            text-align: center;
            margin: 30px 0;
        }}
        .button {{
            display: inline-block;
            padding: 14px 28px;
            margin: 10px;
            background-color: #4285f4;
            color: #ffffff !important;
            text-decoration: none;
            border-radius: 6px;
            font-weight: 600;
            font-size: 16px;
            transition: background-color 0.3s ease;
        }}
        .button:hover {{
            background-color: #3367d6;
        }}
        .button.secondary {{
            background-color: #34a853;
        }}
        .button.secondary:hover {{
            background-color: #2d8e47;
        }}
        .footer {{
            background-color: #f8f9fa;
            padding: 20px;
            text-align: center;
            color: #5f6368;
            font-size: 14px;
            border-top: 1px solid #e8eaed;
        }}
        .footer p {{
            margin: 5px 0;
        }}
        @media only screen and (max-width: 600px) {{
            .email-container {{
                margin: 0;
                border-radius: 0;
            }}
            .content {{
                padding: 20px 15px;
            }}
            .button {{
                display: block;
                margin: 10px 0;
            }}
        }}
    </style>
</head>
<body>
    <div class="email-container">
        <!-- Header -->
        <div class="header">
            <div class="icon">✅</div>
            <h1>Meeting Confirmed!</h1>
        </div>
        
        <!-- Content -->
        <div class="content">
            <p class="greeting">Hello {contact_name},</p>
            
            <p>Great news! Your meeting has been successfully scheduled.</p>
            
            <!-- Meeting Details -->
            <div class="meeting-details">
                <h2>📅 Meeting Details</h2>
                
                <div class="detail-row">
                    <span class="detail-label">Title:</span>
                    <span class="detail-value">{title}</span>
                </div>
                
                <div class="detail-row">
                    <span class="detail-label">Date & Time:</span>
                    <span class="detail-value">{start_time}</span>
                </div>
                
                {f'''
                <div class="detail-row">
                    <span class="detail-label">Duration:</span>
                    <span class="detail-value">Until {end_time}</span>
                </div>
                ''' if end_time else ''}
                
                {f'''
                <div class="detail-row">
                    <span class="detail-label">Purpose:</span>
                    <span class="detail-value">{purpose}</span>
                </div>
                ''' if purpose else ''}
            </div>
            
            <!-- Action Buttons -->
            <div class="button-container">
                {f'''
                <a href="{meet_link}" class="button">
                    🎥 Join Google Meet
                </a>
                ''' if meet_link else ''}
                
                {f'''
                <a href="{calendar_link}" class="button secondary">
                    📆 View in Calendar
                </a>
                ''' if calendar_link else ''}
            </div>
            
            <p>We look forward to meeting with you!</p>
            
            <p style="margin-top: 30px; color: #5f6368; font-size: 14px;">
                <strong>Note:</strong> A calendar invite has been sent to your email. 
                Please check your inbox and add it to your calendar.
            </p>
        </div>
        
        <!-- Footer -->
        <div class="footer">
            <p><strong>{tenant_name}</strong></p>
            <p>This is an automated confirmation email.</p>
        </div>
    </div>
</body>
</html>
        """
        
        return html.strip()

    def _create_plain_text_email(
        self, 
        contact_name: str, 
        meeting_details: Dict[str, Any]
    ) -> str:
        """
        ✅ Phase 3: Create plain text email (fallback for email clients that don't support HTML).
        
        Args:
            contact_name: Recipient's name
            meeting_details: Meeting details dict
        
        Returns:
            Plain text email content
        """
        title = meeting_details.get('title', 'Meeting')
        purpose = meeting_details.get('purpose', '')
        start_time = meeting_details.get('formatted_start_time', meeting_details.get('start_time', ''))
        meet_link = meeting_details.get('meet_link', '')
        calendar_link = meeting_details.get('calendar_link', '')
        
        tenant_name = self.tenant.name or "AI Assistant"
        
        text = f"""Hello {contact_name},

✅ MEETING CONFIRMED

Your meeting has been successfully scheduled!

📅 MEETING DETAILS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Title:      {title}
Date/Time:  {start_time}
{f'Purpose:    {purpose}' if purpose else ''}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

{f'''🎥 JOIN GOOGLE MEET
{meet_link}

''' if meet_link else ''}
{f'''📆 VIEW IN CALENDAR
{calendar_link}

''' if calendar_link else ''}
We look forward to meeting with you!

NOTE: A calendar invite has been sent to your email. 
Please check your inbox and add it to your calendar.

Best regards,
{tenant_name}

---
This is an automated confirmation email.
"""
        
        return text.strip()


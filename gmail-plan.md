# 📧 Gmail Integration & Meeting Confirmation System - Implementation Plan

## 🎯 Project Overview

**Goal:** Implement a complete meeting confirmation email system with Google Meet links, HTML templates, Gmail API integration, and calendar invite attachments.

**Approach:** Combine Calendar + Gmail OAuth scopes in a single authorization flow, then implement all 4 phases for a production-ready email system.

---

## 📊 Current State

### ✅ What We Have
- Google Calendar OAuth configured and working
- Basic email confirmation using Django `send_mail()`
- Plain text email template
- Calendar event creation in Google Calendar
- Meeting booking flow working end-to-end

### ❌ What's Missing
- Google Meet link generation
- Gmail OAuth scopes (defined but not requested)
- HTML email templates
- Gmail API integration
- Calendar invite (.ics) attachments
- Professional email design

---

## 🚀 Implementation Plan - All 4 Phases

### **Phase 1: Combined OAuth Scopes (Calendar + Gmail)**
**Goal:** Request both Calendar and Gmail scopes in one OAuth flow

**Files to Modify:**
1. `ai_assistant/services/google_oauth.py`
2. `ai_assistant/services/views.py`

**Changes:**

#### 1.1 Update OAuth Scopes (`google_oauth.py`)

```python
# Line ~28-40 - Replace CALENDAR_SCOPES and EMAIL_SCOPES with combined approach

class GoogleOAuthService:
    """Service for handling Google OAuth2 flows and API access."""

    # ✅ NEW: Combined scopes for both Calendar and Gmail
    ALL_SCOPES = [
        # Calendar scopes
        'https://www.googleapis.com/auth/calendar',
        'https://www.googleapis.com/auth/calendar.events',
        
        # Gmail scopes
        'https://www.googleapis.com/auth/gmail.send',
        'https://www.googleapis.com/auth/gmail.readonly',
        
        # User info scopes
        'https://www.googleapis.com/auth/userinfo.email',
        'https://www.googleapis.com/auth/userinfo.profile',
    ]
    
    # Keep old scopes for backward compatibility (reference only)
    CALENDAR_SCOPES = ALL_SCOPES  # Use all scopes
    EMAIL_SCOPES = ALL_SCOPES      # Use all scopes
```

#### 1.2 Update Authorization URL Method (`google_oauth.py`)

```python
# Line ~64-103 - Update get_authorization_url()

def get_authorization_url(self, service_type: str, state: str = None) -> str:
    """
    Generate Google OAuth authorization URL.
    
    Now requests ALL scopes (Calendar + Gmail) regardless of service_type.
    This allows users to authorize once and get both services.
    
    Args:
        service_type: 'google_calendar' or 'google_email' (for routing only)
        state: Optional state parameter for OAuth flow
    
    Returns:
        Authorization URL
    """
    # ✅ CHANGE: Always use ALL_SCOPES
    scopes = self.ALL_SCOPES
    
    flow = Flow.from_client_config(
        {
            'web': {
                'client_id': self.client_id,
                'client_secret': self.client_secret,
                'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                'token_uri': 'https://oauth2.googleapis.com/token',
                'redirect_uris': [self.redirect_uri],
            }
        },
        scopes=scopes,
    )
    flow.redirect_uri = self.redirect_uri

    authorization_url, _ = flow.authorization_url(
        access_type='offline',
        include_granted_scopes='true',
        prompt='consent',  # Force consent to get refresh token
        state=state,
    )

    return authorization_url
```

#### 1.3 Update Token Exchange Method (`google_oauth.py`)

```python
# Line ~105-231 - Update exchange_code_for_tokens()

def exchange_code_for_tokens(self, code: str, service_type: str) -> Dict[str, Any]:
    """
    Exchange authorization code for access and refresh tokens.
    
    Now handles combined scopes (Calendar + Gmail).
    
    Args:
        code: Authorization code from OAuth callback
        service_type: 'google_calendar' or 'google_email' (for logging only)
    
    Returns:
        Dictionary with tokens and user info
    """
    # ✅ CHANGE: Always use ALL_SCOPES
    scopes = self.ALL_SCOPES
    
    # ... rest of method stays the same, but uses ALL_SCOPES
```

#### 1.4 Add Gmail Service Method (`google_oauth.py`)

```python
# Add after get_calendar_service() method (after line ~326)

def get_gmail_service(self, service_connection: ServiceConnection):
    """
    Get Gmail API service client.
    
    Args:
        service_connection: ServiceConnection instance (google_email type)
    
    Returns:
        Gmail API service
    """
    # Check and refresh token if needed
    if service_connection.needs_refresh:
        if not self.refresh_access_token(service_connection):
            raise Exception("Failed to refresh access token")

    # Reload from DB to get updated token
    service_connection.refresh_from_db()

    credentials = Credentials(
        token=service_connection.access_token,
        refresh_token=service_connection.refresh_token,
        token_uri='https://oauth2.googleapis.com/token',
        client_id=self.client_id,
        client_secret=self.client_secret,
        scopes=self.ALL_SCOPES,
    )

    return build('gmail', 'v1', credentials=credentials)
```

#### 1.5 Update OAuth Callback to Create Both Connections (`views.py`)

```python
# Line ~202-360 - Update google_calendar_callback()

@ratelimit(key='ip', rate='20/h', method='GET', block=True)
@api_view(['GET'])
@permission_classes([])
def google_calendar_callback(request):
    """
    Handle Google Calendar OAuth callback.
    
    ✅ NEW: Now creates BOTH Calendar and Email connections with same tokens.
    """
    
    # ... existing code to validate state, get tenant, etc. (keep as is)
    
    try:
        oauth_service = GoogleOAuthService()
        
        # Exchange code for tokens
        token_data = oauth_service.exchange_code_for_tokens(
            code=code,
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
        )

        # ✅ CHANGE 1: Create/Update Calendar connection
        calendar_conn, calendar_created = ServiceConnection.objects.update_or_create(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
            provider=ServiceConnection.PROVIDER_GOOGLE,
            defaults={
                'access_token': token_data['access_token'],
                'refresh_token': token_data['refresh_token'],
                'expires_at': _ensure_timezone_aware(token_data['expires_at']),
                'service_account_id': token_data['service_account_id'],
                'is_active': True,
                'connected_at': timezone.now(),
            }
        )
        
        # ✅ NEW: Also create/update Email connection (same tokens!)
        email_conn, email_created = ServiceConnection.objects.update_or_create(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_GOOGLE_EMAIL,
            provider=ServiceConnection.PROVIDER_GOOGLE,
            defaults={
                'access_token': token_data['access_token'],
                'refresh_token': token_data['refresh_token'],
                'expires_at': _ensure_timezone_aware(token_data['expires_at']),
                'service_account_id': token_data['service_account_id'],
                'is_active': True,
                'connected_at': timezone.now(),
            }
        )

        logger.info(
            f"✅ OAuth callback successful for tenant {tenant.id}: "
            f"Calendar {'created' if calendar_created else 'updated'}, "
            f"Email {'created' if email_created else 'updated'}"
        )

        # ... rest of callback (redirect, etc.) stays the same
```

---

### **Phase 2: Google Meet Link Generation**
**Goal:** Automatically create Google Meet links when booking meetings

**Files to Modify:**
1. `ai_assistant/agents/calendar_agent.py`

**Changes:**

#### 2.1 Update Event Creation to Request Google Meet (`calendar_agent.py`)

```python
# Line ~1139-1150 - Update _create_google_calendar_event_direct()

def _create_google_calendar_event_direct(
    self,
    service_connection: ServiceConnection,
    title: str,
    description: str,
    start_time: datetime,
    end_time: datetime,
    attendee_email: str | None,
    tz_str: str | None = None,
) -> Dict[str, Any]:  # ✅ CHANGE: Return dict with event_id and meet_link
    """
    Create Google Calendar event with Google Meet conference link.
    
    Returns:
        Dict with event_id, meet_link, and html_link
    """
    try:
        import uuid  # Add import at top of file
        
        calendar_service = self.oauth_service.get_calendar_service(service_connection)
        calendar_id = self._resolve_calendar_id(service_connection)

        # ... existing timezone handling code (keep as is)
        
        # Format event for Google Calendar API
        event = {
            'summary': title,
            'description': description or '',
            'start': {
                'dateTime': start_rfc3339,
                'timeZone': tz_str,
            },
            'end': {
                'dateTime': end_rfc3339,
                'timeZone': tz_str,
            },
            # ✅ NEW: Request Google Meet conference
            'conferenceData': {
                'createRequest': {
                    'requestId': f"meet-{uuid.uuid4()}",  # Unique request ID
                    'conferenceSolutionKey': {
                        'type': 'hangoutsMeet'  # Google Meet
                    },
                }
            },
        }

        # Add attendees if email provided
        if attendee_email:
            event['attendees'] = [{'email': attendee_email}]

        logger.info(f"Creating Google Calendar event with Meet link: {event['summary']}")
        
        # ✅ CHANGE: Add conferenceDataVersion=1 and sendUpdates='all'
        created_event = calendar_service.events().insert(
            calendarId=calendar_id,
            body=event,
            conferenceDataVersion=1,  # Required to create Meet link
            sendUpdates='all',  # Send calendar invites to attendees
        ).execute()

        event_id = created_event.get('id')
        if not event_id:
            logger.error(f"Google Calendar API returned event without ID: {created_event}")
            raise ValueError("Google Calendar API did not return an event ID")
        
        # ✅ NEW: Extract Google Meet link
        meet_link = None
        conference_data = created_event.get('conferenceData', {})
        if conference_data:
            entry_points = conference_data.get('entryPoints', [])
            for entry in entry_points:
                if entry.get('entryPointType') == 'video':
                    meet_link = entry.get('uri')
                    break
        
        # Get HTML link to view event in Google Calendar
        html_link = created_event.get('htmlLink')
        
        logger.info(
            f"✅ Created Google Calendar event: {event_id}, "
            f"Meet link: {meet_link or 'Not generated'}"
        )
        
        # ✅ CHANGE: Return dict instead of just event_id
        return {
            'event_id': event_id,
            'meet_link': meet_link,
            'html_link': html_link,
        }

    except Exception as e:
        error_msg = f"Failed to create Google Calendar event: {str(e)}"
        logger.error(error_msg, exc_info=True)
        raise Exception(error_msg) from e
```

#### 2.2 Update _book_meeting to Handle New Return Format (`calendar_agent.py`)

```python
# Line ~624-632 - Update _book_meeting() where it calls _create_google_calendar_event_direct()

# CRITICAL: Create Google Calendar event FIRST
google_event_data = None
if self.oauth_service:
    try:
        # ✅ CHANGE: Now returns dict with event_id, meet_link, html_link
        google_event_data = self._create_google_calendar_event_direct(
            locked_service_connection,
            event_title,
            event_description,
            meeting_time["start"],
            meeting_time["end"],
            contact_email,
            tz_string,
        )
        
        if not google_event_data or not google_event_data.get('event_id'):
            return {
                "success": False,
                "error": "Failed to create event in Google Calendar. Please try again.",
            }
        
        google_event_id = google_event_data['event_id']
        meet_link = google_event_data.get('meet_link')
        html_link = google_event_data.get('html_link')
            
    except Exception as e:
        logger.error(f"Failed to create Google Calendar event: {e}", exc_info=True)
        return {
            "success": False,
            "error": f"Failed to create event in Google Calendar: {str(e)}. Please try again.",
        }
```

#### 2.3 Update Return Statement to Include Meet Link (`calendar_agent.py`)

```python
# Line ~712-725 - Update return statement in _book_meeting()

# Return success response
return {
    "success": True,
    "meeting_details": {
        "event_id": str(calendar_event.id),
        "google_event_id": google_event_id,
        "start_time": calendar_event.start_at.isoformat(),
        "end_time": calendar_event.end_at.isoformat(),
        "formatted_start_time": formatted_start,
        "formatted_end_time": formatted_end,
        "title": calendar_event.title,
        "purpose": meeting_purpose,
        "contact_name": contact_name,
        "contact_email": contact_email,
        # ✅ NEW: Include Meet link and calendar link
        "meet_link": meet_link,
        "calendar_link": html_link,
    },
}
```

#### 2.4 Store Meet Link in CalendarEvent Metadata (`calendar_agent.py`)

```python
# Line ~655-670 - Update CalendarEvent creation in _book_meeting()

calendar_event = CalendarEvent.objects.create(
    tenant=self.tenant,
    title=event_title,
    description=event_description,
    start_at=meeting_time["start"],
    end_at=meeting_time["end"],
    timezone=tz_string,
    external_id=google_event_id,
    organizer_email=self.tenant.primary_contact_email or "",
    status=CalendarEvent.STATUS_SCHEDULED,
    attendees=[contact_email] if contact_email else [],
    metadata={
        "contact_name": contact_name,
        "contact_id": str(contact.id) if contact else None,
        # ✅ NEW: Store Meet link and calendar link
        "meet_link": meet_link,
        "calendar_link": html_link,
    },
)
```

---

### **Phase 3: HTML Email Templates**
**Goal:** Create professional HTML email templates with Meet link buttons

**Files to Modify:**
1. `ai_assistant/agents/email_agent.py`

**Changes:**

#### 3.1 Add HTML Template Method (`email_agent.py`)

```python
# Add after _send_invite() method (after line ~151)

def _create_html_email(
    self, 
    contact_name: str, 
    meeting_details: Dict[str, Any]
) -> str:
    """
    Create beautiful HTML email template with Google Meet link.
    
    Args:
        contact_name: Recipient's name
        meeting_details: Meeting details dict
    
    Returns:
        HTML email content
    """
    title = meeting_details.get('title', 'Meeting')
    purpose = meeting_details.get('purpose', '')
    start_time = meeting_details.get('formatted_start_time', meeting_details.get('start_time', ''))
    end_time = meeting_details.get('formatted_end_time', meeting_details.get('end_time', ''))
    meet_link = meeting_details.get('meet_link')
    calendar_link = meeting_details.get('calendar_link')
    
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
    
    return html
```

#### 3.2 Add Plain Text Template Method (`email_agent.py`)

```python
# Add after _create_html_email()

def _create_plain_text_email(
    self, 
    contact_name: str, 
    meeting_details: Dict[str, Any]
) -> str:
    """
    Create plain text email (fallback for email clients that don't support HTML).
    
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
    
    return text
```

#### 3.3 Update _send_confirmation to Use HTML (`email_agent.py`)

```python
# Line ~73-143 - Update _send_confirmation()

def _send_confirmation(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
    """Send meeting confirmation email with HTML template."""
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
    
    # ✅ NEW: Create both HTML and plain text versions
    html_content = self._create_html_email(contact_name, meeting_details)
    plain_text = self._create_plain_text_email(contact_name, meeting_details)

    # Check if email is configured
    if not hasattr(settings, 'EMAIL_HOST') or not settings.EMAIL_HOST:
        logger.warning("Email not configured. Skipping email send.")
        return {
            "success": False,
            "error": "Email service not configured.",
        }
    
    try:
        # ✅ CHANGE: Use EmailMultiAlternatives for HTML support
        from django.core.mail import EmailMultiAlternatives
        
        email = EmailMultiAlternatives(
            subject=subject,
            body=plain_text,  # Plain text version
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com'),
            to=[to_email],
        )
        
        # Attach HTML version
        email.attach_alternative(html_content, "text/html")
        
        # Send email
        email.send(fail_silently=False)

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
```

---

### **Phase 4: Gmail API Integration**
**Goal:** Send emails via Gmail API for better reliability and deliverability

**Files to Modify:**
1. `ai_assistant/agents/email_agent.py`

**Changes:**

#### 4.1 Add Gmail Connection Check (`email_agent.py`)

```python
# Add at the beginning of EmailAgent class (after __init__ if exists, or as first method)

def _has_gmail_connection(self) -> bool:
    """
    Check if Gmail API is connected for this tenant.
    
    Returns:
        True if Gmail connection exists and is active
    """
    try:
        from tenancy.models import ServiceConnection
        
        conn = ServiceConnection.objects.for_tenant(self.tenant).filter(
            service_type=ServiceConnection.SERVICE_GOOGLE_EMAIL,
            is_active=True,
        ).first()
        
        return conn is not None
    except Exception as e:
        logger.warning(f"Error checking Gmail connection: {e}")
        return False

def _get_gmail_service(self):
    """
    Get Gmail API service for this tenant.
    
    Returns:
        Gmail API service
    
    Raises:
        Exception if Gmail not connected or service unavailable
    """
    from tenancy.models import ServiceConnection
    from services.google_oauth import GoogleOAuthService
    
    # Get Gmail connection
    conn = ServiceConnection.objects.for_tenant(self.tenant).filter(
        service_type=ServiceConnection.SERVICE_GOOGLE_EMAIL,
        is_active=True,
    ).first()
    
    if not conn:
        raise Exception("Gmail not connected")
    
    # Get Gmail service
    oauth_service = GoogleOAuthService()
    return oauth_service.get_gmail_service(conn)
```

#### 4.2 Add Gmail API Send Method (`email_agent.py`)

```python
# Add after _get_gmail_service()

def _send_via_gmail_api(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Send confirmation email via Gmail API.
    
    Args:
        input_data: Email data (to_email, to_name, meeting_details)
    
    Returns:
        Result dict with success status
    """
    to_email = input_data.get("to_email")
    contact_name = input_data.get("to_name") or input_data.get("contact_name", "Guest")
    meeting_details = input_data.get("meeting_details", {})
    
    try:
        # Get Gmail service
        gmail_service = self._get_gmail_service()
        
        # Create email message
        from email.mime.text import MIMEText
        from email.mime.multipart import MIMEMultipart
        import base64
        
        # Create multipart message
        message = MIMEMultipart('alternative')
        message['to'] = to_email
        message['from'] = self.tenant.primary_contact_email or 'noreply@example.com'
        message['subject'] = f"✅ Meeting Confirmed: {meeting_details.get('title', 'Meeting')}"
        
        # Create plain text and HTML parts
        plain_text = self._create_plain_text_email(contact_name, meeting_details)
        html_content = self._create_html_email(contact_name, meeting_details)
        
        # Attach both versions
        text_part = MIMEText(plain_text, 'plain', 'utf-8')
        html_part = MIMEText(html_content, 'html', 'utf-8')
        
        message.attach(text_part)
        message.attach(html_part)
        
        # Encode message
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
```

#### 4.3 Add Django Email Fallback Method (`email_agent.py`)

```python
# Rename existing _send_confirmation to _send_via_django_email

def _send_via_django_email(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Send confirmation email via Django email backend (fallback).
    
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
        logger.warning("Email not configured. Skipping email send.")
        return {
            "success": False,
            "error": "Email service not configured.",
        }
    
    try:
        from django.core.mail import EmailMultiAlternatives
        
        email = EmailMultiAlternatives(
            subject=subject,
            body=plain_text,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com'),
            to=[to_email],
        )
        
        email.attach_alternative(html_content, "text/html")
        email.send(fail_silently=False)

        logger.info(f"✅ Email sent via Django backend to {to_email}")

        self.log_execution(
            status="completed",
            input_data=input_data,
            output_data={
                "email_sent": True,
                "recipient": to_email,
                "method": "django_email",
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
```

#### 4.4 Update Main _send_confirmation Method (`email_agent.py`)

```python
# Replace the execute() method's _send_confirmation call logic

def _send_confirmation(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Send meeting confirmation email.
    
    Tries Gmail API first, falls back to Django email if Gmail unavailable.
    
    Args:
        input_data: Email data (to_email, to_name, meeting_details)
    
    Returns:
        Result dict with success status
    """
    # Try Gmail API first
    if self._has_gmail_connection():
        try:
            logger.info("Attempting to send via Gmail API...")
            return self._send_via_gmail_api(input_data)
        except Exception as e:
            logger.warning(f"Gmail API failed, falling back to Django email: {e}")
            # Continue to fallback
    else:
        logger.info("Gmail not connected, using Django email backend")
    
    # Fallback to Django email
    return self._send_via_django_email(input_data)
```

---

### **Phase 5: Calendar Invite Attachment (.ics)**
**Goal:** Add calendar invite file attachment for compatibility with all calendar apps

**Files to Modify:**
1. `ai_assistant/agents/email_agent.py`

**Changes:**

#### 5.1 Add iCalendar Generator Method (`email_agent.py`)

```python
# Add after _create_plain_text_email()

def _create_ics_attachment(self, meeting_details: Dict[str, Any]) -> str:
    """
    Create iCalendar (.ics) file content for calendar invite.
    
    Args:
        meeting_details: Meeting details dict
    
    Returns:
        iCalendar format string
    """
    from datetime import datetime
    import uuid
    
    # Parse times (they're in ISO format)
    try:
        start_time = datetime.fromisoformat(meeting_details['start_time'].replace('Z', '+00:00'))
        end_time = datetime.fromisoformat(meeting_details['end_time'].replace('Z', '+00:00'))
    except Exception as e:
        logger.error(f"Failed to parse meeting times for .ics: {e}")
        return ""
    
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
    organizer_email = self.tenant.primary_contact_email or 'noreply@example.com'
    organizer_name = self.tenant.name or 'AI Assistant'
    
    # Create iCal content
    ics_content = f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//AI Assistant//Meeting Scheduler//EN
METHOD:REQUEST
CALSCALE:GREGORIAN
BEGIN:VEVENT
UID:{google_event_id}@{self.tenant.slug or 'ai-assistant'}.com
DTSTAMP:{dtstamp}
DTSTART:{start_ical}
DTEND:{end_ical}
SUMMARY:{title}
DESCRIPTION:{purpose}\\n\\n{f'Join via Google Meet: {meet_link}' if meet_link else ''}
LOCATION:{meet_link if meet_link else ''}
STATUS:CONFIRMED
SEQUENCE:0
ORGANIZER;CN={organizer_name}:mailto:{organizer_email}
ATTENDEE;CN={contact_name};RSVP=TRUE;PARTSTAT=NEEDS-ACTION;ROLE=REQ-PARTICIPANT:mailto:{contact_email}
TRANSP:OPAQUE
END:VEVENT
END:VCALENDAR"""
    
    return ics_content
```

#### 5.2 Update Gmail API Send to Include .ics (`email_agent.py`)

```python
# Update _send_via_gmail_api() to include .ics attachment

def _send_via_gmail_api(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
    """Send confirmation email via Gmail API with .ics attachment."""
    # ... existing code up to message creation ...
    
    try:
        gmail_service = self._get_gmail_service()
        
        from email.mime.text import MIMEText
        from email.mime.multipart import MIMEMultipart
        from email.mime.base import MIMEBase
        from email import encoders
        import base64
        
        # ✅ CHANGE: Use 'mixed' for attachments
        message = MIMEMultipart('mixed')
        message['to'] = to_email
        message['from'] = self.tenant.primary_contact_email or 'noreply@example.com'
        message['subject'] = f"✅ Meeting Confirmed: {meeting_details.get('title', 'Meeting')}"
        
        # Create alternative part for text/html
        alternative = MIMEMultipart('alternative')
        
        plain_text = self._create_plain_text_email(contact_name, meeting_details)
        html_content = self._create_html_email(contact_name, meeting_details)
        
        text_part = MIMEText(plain_text, 'plain', 'utf-8')
        html_part = MIMEText(html_content, 'html', 'utf-8')
        
        alternative.attach(text_part)
        alternative.attach(html_part)
        
        # Attach alternative part to main message
        message.attach(alternative)
        
        # ✅ NEW: Add .ics calendar invite attachment
        ics_content = self._create_ics_attachment(meeting_details)
        if ics_content:
            ics_part = MIMEBase('text', 'calendar', method='REQUEST', name='meeting.ics')
            ics_part.set_payload(ics_content.encode('utf-8'))
            encoders.encode_base64(ics_part)
            ics_part.add_header('Content-Disposition', 'attachment', filename='meeting.ics')
            ics_part.add_header('Content-Class', 'urn:content-classes:calendarmessage')
            message.attach(ics_part)
            logger.info("✅ Added .ics calendar invite to email")
        
        # ... rest of method (encode and send) ...
```

#### 5.3 Update Django Email Send to Include .ics (`email_agent.py`)

```python
# Update _send_via_django_email() to include .ics attachment

def _send_via_django_email(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
    """Send confirmation email via Django with .ics attachment."""
    # ... existing code up to email creation ...
    
    try:
        from django.core.mail import EmailMultiAlternatives
        
        email = EmailMultiAlternatives(
            subject=subject,
            body=plain_text,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com'),
            to=[to_email],
        )
        
        email.attach_alternative(html_content, "text/html")
        
        # ✅ NEW: Add .ics calendar invite attachment
        ics_content = self._create_ics_attachment(meeting_details)
        if ics_content:
            email.attach('meeting.ics', ics_content, 'text/calendar; method=REQUEST')
            logger.info("✅ Added .ics calendar invite to email")
        
        email.send(fail_silently=False)
        
        # ... rest of method ...
```

---

## 📋 Testing Checklist

### Phase 1: OAuth Testing
- [ ] Existing users can re-authorize and get both Calendar + Gmail scopes
- [ ] New users get both connections created after OAuth
- [ ] Both ServiceConnection records created with same tokens
- [ ] Token refresh works for both connections
- [ ] Check `/api/v1/services/status/` shows both services connected

### Phase 2: Google Meet Link Testing
- [ ] Meet link generated when booking meeting
- [ ] Meet link included in meeting_details
- [ ] Meet link stored in CalendarEvent.metadata
- [ ] Meet link visible in Google Calendar event
- [ ] Attendees receive calendar invite with Meet link

### Phase 3: HTML Email Testing
- [ ] HTML email renders correctly in Gmail
- [ ] HTML email renders correctly in Outlook
- [ ] HTML email renders correctly on mobile
- [ ] Plain text fallback works
- [ ] Meet link button clickable
- [ ] Calendar link button clickable
- [ ] Responsive design works on small screens

### Phase 4: Gmail API Testing
- [ ] Email sent via Gmail API when connected
- [ ] Falls back to Django email when Gmail not connected
- [ ] Falls back to Django email when Gmail API fails
- [ ] Email appears in Gmail "Sent" folder
- [ ] Email tracking works (message_id returned)
- [ ] Token refresh works before sending

### Phase 5: Calendar Invite Testing
- [ ] .ics file attached to email
- [ ] .ics file opens in calendar apps (Google Calendar, Outlook, Apple Calendar)
- [ ] Event details correct in .ics file
- [ ] Meet link included in .ics LOCATION field
- [ ] Attendee can accept/decline from .ics file

---

## 🚨 Important Notes

### For Existing Users
- Users who already authorized Calendar access need to **re-authorize** to get Gmail scopes
- Show a friendly prompt: "Please reconnect your Google account to enable email confirmations"
- Old Calendar connections will continue to work, but emails won't send via Gmail API

### Google OAuth Verification
- Gmail scopes are "sensitive" - Google may require OAuth verification
- Be prepared to submit app for verification if you have many users
- For development/testing, you can add test users in Google Cloud Console

### Error Handling
- Always have fallback: Gmail API → Django Email → Log error
- Never fail a booking because email failed
- Log all email failures for debugging

### Security
- Tokens are encrypted at rest (already implemented)
- Never log full tokens
- Refresh tokens automatically before they expire
- Revoke tokens when user disconnects

### Performance
- Gmail API is async-ready (can be made async in future)
- Consider Celery for email sending in background
- Cache Gmail service instances (optional optimization)

---

## 📊 Estimated Timeline

| Phase | Task | Time | Complexity |
|-------|------|------|------------|
| **Phase 1** | Combined OAuth Scopes | 2-3 hours | Medium |
| **Phase 2** | Google Meet Link | 2-3 hours | Medium |
| **Phase 3** | HTML Email Templates | 2-3 hours | Low-Medium |
| **Phase 4** | Gmail API Integration | 3-4 hours | Medium-High |
| **Phase 5** | Calendar Invite (.ics) | 2-3 hours | Medium |
| **Testing** | All Phases | 3-4 hours | - |
| **Total** | | **14-20 hours** | **Medium** |

---

## 🎯 Success Criteria

### Phase 1 Success
- ✅ OAuth requests both Calendar + Gmail scopes
- ✅ Both ServiceConnection records created
- ✅ Token refresh works for both
- ✅ `/api/v1/services/status/` shows both connected

### Phase 2 Success
- ✅ Google Meet link generated for all bookings
- ✅ Meet link returned in API response
- ✅ Meet link stored in database
- ✅ Attendees receive calendar invite with Meet link

### Phase 3 Success
- ✅ Beautiful HTML email sent
- ✅ Responsive design works on all devices
- ✅ Plain text fallback works
- ✅ Branding consistent with tenant

### Phase 4 Success
- ✅ Emails sent via Gmail API when available
- ✅ Automatic fallback to Django email
- ✅ Email appears in Gmail "Sent" folder
- ✅ Message ID tracked for debugging

### Phase 5 Success
- ✅ .ics file attached to all emails
- ✅ .ics opens in all major calendar apps
- ✅ Event details accurate in .ics
- ✅ Meet link included in .ics

---

## 🚀 Ready to Implement!

**All phases planned and ready to go!**

When you're ready to start implementation, just say:
- "Start Phase 1" - OAuth scopes
- "Start Phase 2" - Google Meet links
- "Start Phase 3" - HTML templates
- "Start Phase 4" - Gmail API
- "Start Phase 5" - Calendar invites
- "Start all phases" - Implement everything!

---

**Status:** ✅ Planning Complete - Awaiting Implementation Approval

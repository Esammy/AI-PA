"""
Calendar Agent - Handles Google Calendar integration for meeting scheduling.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict

from django.utils import timezone

from tenancy.models import CalendarEvent, Contact, ServiceConnection

from .base_agent import BaseAgent

logger = logging.getLogger(__name__)


class CalendarAgent(BaseAgent):
    """
    Calendar Agent handles calendar operations.
    
    Functions:
    - Check availability
    - Book appointments
    - Create calendar events
    - Handle rescheduling
    """

    def __init__(self, tenant, **kwargs):
        super().__init__(tenant, **kwargs)
        self.oauth_service = None
        self._check_oauth_service()

    def _check_oauth_service(self):
        """Check if Google OAuth service is available."""
        try:
            from services.google_oauth import GoogleOAuthService
            self.oauth_service = GoogleOAuthService()
        except ValueError as e:
            # OAuth credentials not configured - this is expected in development
            logger.warning(f"Google OAuth service not configured: {e}")
            self.oauth_service = None
        except Exception as e:
            logger.warning(f"Google OAuth service not available: {e}")
            self.oauth_service = None

    def _check_calendar_access(self) -> tuple[bool, ServiceConnection | None, str | None]:
        """
        Check if calendar is connected.
        
        Returns:
            (has_access, service_connection, error_message)
        """
        try:
            service_connection = ServiceConnection.objects.for_tenant(self.tenant).filter(
                service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
                provider=ServiceConnection.PROVIDER_GOOGLE,
                is_active=True,
            ).first()

            if not service_connection:
                return (
                    False,
                    None,
                    "Your Google Calendar is not connected. Please connect your calendar to enable meeting scheduling.",
                )

            # Check if token needs refresh
            if service_connection.needs_refresh and self.oauth_service:
                if not self.oauth_service.refresh_access_token(service_connection):
                    return (
                        False,
                        service_connection,
                        "Failed to refresh calendar access. Please reconnect your Google Calendar.",
                    )

            return (True, service_connection, None)

        except Exception as e:
            logger.error(f"Error checking calendar access: {e}", exc_info=True)
            return (False, None, f"Error checking calendar access: {str(e)}")

    def execute(self, input_data: Dict[str, Any], context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        Execute calendar operation.
        
        Args:
            input_data: {
                "action": "check_availability" | "book_meeting",
                "contact_name": "...",
                "contact_email": "...",
                "meeting_purpose": "...",
                "preferred_times": ["tomorrow 2pm", "next week Monday"],
                "duration_minutes": 30,  # Optional, default 30
            }
            context: Optional context
        
        Returns:
            {
                "success": bool,
                "meeting_details": {
                    "event_id": "...",
                    "start_time": "ISO datetime",
                    "end_time": "ISO datetime",
                    "title": "...",
                },
                "error": str if failed,
            }
        """
        action = input_data.get("action", "book_meeting")

        # Check calendar access first
        has_access, service_connection, error_message = self._check_calendar_access()
        
        if not has_access:
            return {
                "success": False,
                "error": "calendar_not_connected",
                "message": error_message,
                "action_required": {
                    "service": "google_calendar",
                    "connect_url": "/api/v1/services/calendar/google/connect/",
                },
            }

        try:
            if action == "check_availability":
                return self._check_availability(input_data, service_connection)
            elif action == "book_meeting":
                return self._book_meeting(input_data, service_connection)
            else:
                return {
                    "success": False,
                    "error": f"Unknown action: {action}",
                }

        except Exception as e:
            logger.error(f"Calendar agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }

    def _check_availability(
        self, 
        input_data: Dict[str, Any], 
        service_connection: ServiceConnection
    ) -> Dict[str, Any]:
        """Check calendar availability for given time slots."""
        preferred_times = input_data.get("preferred_times", [])
        
        if not self.oauth_service:
            # Fallback to placeholder if OAuth service not available
            return {
                "success": True,
                "available_slots": [{"time": t, "available": True} for t in preferred_times],
                "note": "Using placeholder availability (OAuth service not configured)",
            }

        try:
            calendar_service = self.oauth_service.get_calendar_service(service_connection)
            calendar_id = self.oauth_service.get_calendar_id(service_connection)
            
            available_slots = []
            
            # For now, simplified - in production, parse preferred_times and check actual calendar
            # This is a placeholder implementation
            for time_pref in preferred_times:
                # TODO: Parse time_pref and check actual calendar availability
                available_slots.append({
                    "time": time_pref,
                    "available": True,  # Placeholder - check actual calendar
                })

            return {
                "success": True,
                "available_slots": available_slots,
            }

        except Exception as e:
            logger.error(f"Failed to check availability: {e}", exc_info=True)
            return {
                "success": False,
                "error": f"Failed to check calendar availability: {str(e)}",
            }

    def _book_meeting(
        self, 
        input_data: Dict[str, Any], 
        service_connection: ServiceConnection
    ) -> Dict[str, Any]:
        """Book a meeting in the calendar."""
        contact_name = input_data.get("contact_name", "Guest")
        contact_email = input_data.get("contact_email")
        meeting_purpose = input_data.get("meeting_purpose", "Meeting")
        preferred_times = input_data.get("preferred_times", [])
        duration_minutes = input_data.get("duration_minutes", 30)

        # Get or create contact
        contact = None
        if contact_email:
            try:
                contact = Contact.objects.for_tenant(self.tenant).get(email=contact_email)
            except Contact.DoesNotExist:
                contact = Contact.objects.create(
                    tenant=self.tenant,
                    email=contact_email,
                    first_name=contact_name.split()[0] if contact_name else "",
                    last_name=" ".join(contact_name.split()[1:]) if len(contact_name.split()) > 1 else "",
                    source=Contact.SOURCE_WEB,
                )

        # Determine meeting time (simplified - in production, use proper scheduling logic)
        meeting_time = self._determine_meeting_time(preferred_times, duration_minutes)

        if not meeting_time:
            return {
                "success": False,
                "error": "Could not find available time slot",
            }

        # Create calendar event in database
        try:
            calendar_event = CalendarEvent.objects.create(
                tenant=self.tenant,
                title=f"Meeting with {contact_name}: {meeting_purpose}",
                description=meeting_purpose,
                start_at=meeting_time["start"],
                end_at=meeting_time["end"],
                organizer_email=self.tenant.primary_contact_email or "",
                status=CalendarEvent.STATUS_SCHEDULED,
                attendees=[contact_email] if contact_email else [],
                metadata={
                    "contact_name": contact_name,
                    "contact_id": str(contact.id) if contact else None,
                },
            )

            # Create event in Google Calendar if OAuth service is available
            google_event_id = None
            if self.oauth_service:
                try:
                    google_event_id = self._create_google_calendar_event(
                        service_connection,
                        calendar_event,
                        contact_email,
                    )
                    if google_event_id:
                        calendar_event.external_id = google_event_id
                        calendar_event.save(update_fields=['external_id'])
                except Exception as e:
                    logger.error(f"Failed to create Google Calendar event: {e}", exc_info=True)
                    # Continue even if Google Calendar creation fails - we have DB record

            self.log_execution(
                status="completed",
                input_data=input_data,
                output_data={
                    "event_id": str(calendar_event.id),
                    "meeting_details": {
                        "event_id": str(calendar_event.id),
                        "start_time": calendar_event.start_at.isoformat(),
                        "end_time": calendar_event.end_at.isoformat(),
                        "title": calendar_event.title,
                    },
                },
            )

            return {
                "success": True,
                "meeting_details": {
                    "event_id": str(calendar_event.id),
                    "start_time": calendar_event.start_at.isoformat(),
                    "end_time": calendar_event.end_at.isoformat(),
                    "title": calendar_event.title,
                    "contact_name": contact_name,
                    "contact_email": contact_email,
                    "purpose": meeting_purpose,
                },
            }

        except Exception as e:
            logger.error(f"Failed to create calendar event: {e}", exc_info=True)
            return {
                "success": False,
                "error": f"Failed to create calendar event: {str(e)}",
            }

    def _determine_meeting_time(self, preferred_times: list[str], duration_minutes: int) -> Dict[str, datetime] | None:
        """
        Determine actual meeting time from preferred times.
        
        Simplified implementation - in production, check Google Calendar availability.
        """
        # Simple logic: use first preferred time or default to tomorrow 2pm
        if preferred_times:
            # For now, use a simple default
            # In production, parse preferred_times and check availability
            start_time = timezone.now() + timedelta(days=1)
            start_time = start_time.replace(hour=14, minute=0, second=0, microsecond=0)
        else:
            # Default: tomorrow at 2pm
            start_time = timezone.now() + timedelta(days=1)
            start_time = start_time.replace(hour=14, minute=0, second=0, microsecond=0)

        end_time = start_time + timedelta(minutes=duration_minutes)

        return {
            "start": start_time,
            "end": end_time,
        }

    def _create_google_calendar_event(
        self,
        service_connection: ServiceConnection,
        calendar_event: CalendarEvent,
        attendee_email: str | None,
    ) -> str | None:
        """
        Create event in Google Calendar.
        
        Returns:
            Google Calendar event ID or None if failed
        """
        try:
            calendar_service = self.oauth_service.get_calendar_service(service_connection)
            calendar_id = self.oauth_service.get_calendar_id(service_connection)

            # Format event for Google Calendar API
            event = {
                'summary': calendar_event.title,
                'description': calendar_event.description,
                'start': {
                    'dateTime': calendar_event.start_at.isoformat(),
                    'timeZone': str(calendar_event.timezone),
                },
                'end': {
                    'dateTime': calendar_event.end_at.isoformat(),
                    'timeZone': str(calendar_event.timezone),
                },
            }

            # Add attendees if email provided
            if attendee_email:
                event['attendees'] = [{'email': attendee_email}]

            # Create event
            created_event = calendar_service.events().insert(
                calendarId=calendar_id,
                body=event,
            ).execute()

            return created_event.get('id')

        except Exception as e:
            logger.error(f"Failed to create Google Calendar event: {e}", exc_info=True)
            return None


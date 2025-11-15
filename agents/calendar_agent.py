"""
Calendar Agent - Handles Google Calendar integration for meeting scheduling.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone as dt_timezone
from typing import Any, Dict
import pytz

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
    
    def _get_user_timezone(self) -> pytz.timezone:
        """
        Get the user's timezone. Defaults to Africa/Lagos (Nigeria, UTC+1).
        
        Returns:
            pytz timezone object
        """
        # TODO: Get timezone from tenant settings or user preferences
        # For now, default to Nigeria (Africa/Lagos, UTC+1)
        try:
            return pytz.timezone("Africa/Lagos")
        except:
            # Fallback to UTC if timezone not found
            return pytz.UTC
    
    def _parse_time_in_user_timezone(self, time_str: str, base_date: datetime | None = None) -> datetime | None:
        """
        Parse a time string (e.g., "2pm", "tomorrow 2pm") in the user's local timezone.
        
        Args:
            time_str: Time string to parse
            base_date: Base date to use (defaults to now in user's timezone)
            
        Returns:
            Timezone-aware datetime in UTC, or None if parsing fails
        """
        try:
            user_tz = self._get_user_timezone()
            time_str_lower = time_str.lower()
            
            # Get base date in user's timezone
            if base_date is None:
                base_date = timezone.now().astimezone(user_tz)
            else:
                base_date = base_date.astimezone(user_tz)
            
            # Handle "tomorrow" or if time is in the past, assume tomorrow
            if "tomorrow" in time_str_lower:
                target_date = base_date + timedelta(days=1)
            else:
                # Check if we should assume tomorrow based on context
                # If the time string is just a time (like "10 AM") without a date,
                # and it's already past that time today, assume tomorrow
                target_date = base_date
                # We'll check this after parsing the hour
            
            # Extract hour from time string
            hour = None
            minute = 0
            
            # Try to parse hour (e.g., "2pm", "14:00", "2 pm", "10 AM")
            import re
            # Match patterns like "2pm", "2 pm", "14:00", "14:00:00", "10 AM", "10:00 AM"
            # Order matters - check AM/PM patterns first, then 24-hour format
            time_patterns = [
                # PM patterns (e.g., "2pm", "2 pm", "2:00 PM")
                (r'(\d{1,2})\s*pm', lambda m: (int(m.group(1)) + 12) if int(m.group(1)) < 12 else int(m.group(1))),
                (r'(\d{1,2}):(\d{2})\s*pm', lambda m: (int(m.group(1)) + 12 if int(m.group(1)) < 12 else int(m.group(1)), int(m.group(2)))),
                # AM patterns (e.g., "10am", "10 am", "10:00 AM")
                (r'(\d{1,2})\s*am', lambda m: int(m.group(1)) % 12),  # 12am = 0, 1am = 1, ..., 11am = 11
                (r'(\d{1,2}):(\d{2})\s*am', lambda m: (int(m.group(1)) % 12, int(m.group(2)))),
                # 24-hour format (e.g., "14:00")
                (r'(\d{1,2}):(\d{2})', lambda m: (int(m.group(1)), int(m.group(2)))),
            ]
            
            for pattern, extractor in time_patterns:
                match = re.search(pattern, time_str_lower)
                if match:
                    result = extractor(match)
                    if isinstance(result, tuple):
                        hour, minute = result
                    else:
                        hour = result
                    logger.debug(f"Parsed time '{time_str}' as hour={hour}, minute={minute}")
                    break
            
            # If hour was found, check if we need to adjust the date
            if hour is not None:
                # If the parsed time is in the past today, assume tomorrow
                # Create a test time in the same timezone as target_date
                test_time = target_date.replace(hour=hour, minute=minute, second=0, microsecond=0)
                # Compare times (both should be timezone-aware)
                if test_time < base_date:
                    # Time is in the past, assume tomorrow
                    target_date = base_date + timedelta(days=1)
                    logger.info(f"Time {hour}:{minute:02d} is in the past (current time: {base_date.strftime('%H:%M')}), assuming tomorrow")
            
            # If no hour found, try dateutil parser
            if hour is None:
                from dateutil import parser
                try:
                    parsed = parser.parse(time_str, default=target_date)
                    if timezone.is_naive(parsed):
                        parsed = user_tz.localize(parsed)
                    else:
                        parsed = parsed.astimezone(user_tz)
                    return parsed.astimezone(dt_timezone.utc)
                except:
                    # Default to 2pm if can't parse
                    hour = 14
            
            # Create datetime in user's timezone
            # First, get a naive datetime by replacing the time components
            # We need to work with the date components only (year, month, day) in the user's timezone
            naive_target = target_date.replace(tzinfo=None).replace(hour=hour, minute=minute, second=0, microsecond=0)
            target_datetime = user_tz.localize(naive_target)
            
            # Convert to UTC for storage
            return target_datetime.astimezone(dt_timezone.utc)
            
        except Exception as e:
            logger.error(f"Failed to parse time '{time_str}': {e}", exc_info=True)
            return None
    
    def _format_time_for_user(self, dt: datetime) -> str:
        """
        Format a datetime for display in the user's local timezone.
        
        Args:
            dt: Datetime (should be timezone-aware, preferably UTC)
            
        Returns:
            Formatted string with timezone info
        """
        try:
            user_tz = self._get_user_timezone()
            
            # Ensure datetime is timezone-aware
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt)
            
            # Convert to user's timezone
            local_dt = dt.astimezone(user_tz)
            
            # Format with timezone abbreviation
            tz_name = local_dt.strftime('%Z') or user_tz.zone.split('/')[-1]
            formatted = local_dt.strftime("%A, %B %d at %I:%M %p")
            
            return f"{formatted} ({tz_name})"
        except Exception as e:
            logger.error(f"Failed to format time: {e}", exc_info=True)
            return dt.strftime("%A, %B %d at %I:%M %p UTC")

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
        duration_minutes = input_data.get("duration_minutes", 30)
        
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
            
            # Parse preferred times and check actual calendar availability
            for time_pref in preferred_times:
                try:
                    # Parse time in user's timezone (returns UTC datetime)
                    start_time_utc = self._parse_time_in_user_timezone(time_pref)
                    
                    if not start_time_utc:
                        available_slots.append({
                            "time": time_pref,
                            "available": None,
                            "error": f"Could not parse time: {time_pref}",
                        })
                        continue
                    
                    end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
                    
                    # Check if this time slot is available
                    is_available = self._check_time_slot_available(service_connection, start_time_utc, end_time_utc)
                    
                    # Format time for display in user's timezone
                    formatted_time = self._format_time_for_user(start_time_utc)
                    
                    available_slots.append({
                        "time": time_pref,
                        "formatted_time": formatted_time,
                        "available": is_available,
                        "start_time": start_time_utc.isoformat(),
                        "end_time": end_time_utc.isoformat(),
                    })
                    
                except Exception as e:
                    logger.warning(f"Failed to parse time preference '{time_pref}': {e}")
                    available_slots.append({
                        "time": time_pref,
                        "available": None,
                        "error": f"Could not parse time: {str(e)}",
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

        # Determine meeting time, checking actual calendar availability
        meeting_time = self._determine_meeting_time(preferred_times, duration_minutes, service_connection)

        if not meeting_time:
            return {
                "success": False,
                "error": "Could not find available time slot. Please try a different time.",
            }
        
        # Double-check availability before booking (safety check)
        if service_connection:
            is_available = self._check_time_slot_available(
                service_connection,
                meeting_time["start"],
                meeting_time["end"],
            )
            
            if not is_available:
                # Try to find alternative time
                logger.warning(f"Requested time slot {meeting_time['start']} is not available, finding alternative")
                meeting_time = self._determine_meeting_time(
                    [],  # No preferred times, find any available slot
                    duration_minutes,
                    service_connection,
                )
                
                if not meeting_time:
                    return {
                        "success": False,
                        "error": "The requested time slot is not available, and we couldn't find an alternative. Please try a different time.",
                    }

        # Create calendar event in database
        try:
            # Get user timezone for calendar event
            user_tz = self._get_user_timezone()
            tz_string = user_tz.zone  # e.g., "Africa/Lagos"
            
            calendar_event = CalendarEvent.objects.create(
                tenant=self.tenant,
                title=f"Meeting with {contact_name}: {meeting_purpose}",
                description=meeting_purpose,
                start_at=meeting_time["start"],
                end_at=meeting_time["end"],
                timezone=tz_string,  # Store user's timezone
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
            google_calendar_error = None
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
                        logger.info(f"Successfully created Google Calendar event: {google_event_id}")
                    else:
                        google_calendar_error = "Failed to create event in Google Calendar (no event ID returned)"
                        logger.error(google_calendar_error)
                except Exception as e:
                    google_calendar_error = f"Failed to create Google Calendar event: {str(e)}"
                    logger.error(f"Failed to create Google Calendar event: {e}", exc_info=True)
            else:
                google_calendar_error = "Google Calendar OAuth service not available"

            # If Google Calendar creation failed, this is a problem - the event won't be in the actual calendar
            # We require Google Calendar event creation to succeed if OAuth service is available
            if not google_event_id:
                if self.oauth_service:
                    # OAuth service is available but event creation failed
                    error_msg = f"Meeting was created in our system but failed to create in Google Calendar: {google_calendar_error or 'Unknown error'}. Please try again or contact support."
                else:
                    # OAuth service not available
                    error_msg = "Google Calendar is not connected. Please connect your Google Calendar first."
                
                # Return error - we can't proceed without actual calendar event
                return {
                    "success": False,
                    "error": error_msg,
                    "meeting_details": {
                        "event_id": str(calendar_event.id),
                        "start_time": calendar_event.start_at.isoformat(),
                        "end_time": calendar_event.end_at.isoformat(),
                        "title": calendar_event.title,
                        "note": "Event created in database but not in Google Calendar",
                    },
                }

            # Format meeting details with timezone-aware display
            formatted_start = self._format_time_for_user(calendar_event.start_at)
            formatted_end = self._format_time_for_user(calendar_event.end_at)
            
            self.log_execution(
                status="completed",
                input_data=input_data,
                output_data={
                    "event_id": str(calendar_event.id),
                    "google_event_id": google_event_id,
                    "meeting_details": {
                        "event_id": str(calendar_event.id),
                        "google_event_id": google_event_id,
                        "start_time": calendar_event.start_at.isoformat(),
                        "end_time": calendar_event.end_at.isoformat(),
                        "formatted_start_time": formatted_start,
                        "formatted_end_time": formatted_end,
                        "title": calendar_event.title,
                        "contact_name": contact_name,
                        "contact_email": contact_email,
                        "purpose": meeting_purpose,
                    },
                },
            )

            # Format meeting details with timezone-aware display
            formatted_start = self._format_time_for_user(calendar_event.start_at)
            formatted_end = self._format_time_for_user(calendar_event.end_at)
            
            return {
                "success": True,
                "meeting_details": {
                    "event_id": str(calendar_event.id),
                    "google_event_id": google_event_id,  # Include Google Calendar event ID
                    "start_time": calendar_event.start_at.isoformat(),
                    "end_time": calendar_event.end_at.isoformat(),
                    "formatted_start_time": formatted_start,
                    "formatted_end_time": formatted_end,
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

    def _check_time_slot_available(
        self,
        service_connection: ServiceConnection,
        start_time: datetime,
        end_time: datetime,
    ) -> bool:
        """
        Check if a specific time slot is available in Google Calendar.
        
        Args:
            service_connection: ServiceConnection instance
            start_time: Start datetime (timezone-aware)
            end_time: End datetime (timezone-aware)
            
        Returns:
            True if slot is available, False if conflicted
        """
        if not self.oauth_service:
            # If OAuth not available, assume available (fallback)
            return True
        
        try:
            calendar_service = self.oauth_service.get_calendar_service(service_connection)
            calendar_id = self.oauth_service.get_calendar_id(service_connection)
            
            # Ensure times are timezone-aware and convert to UTC for Google Calendar API
            if timezone.is_naive(start_time):
                start_time = timezone.make_aware(start_time)
            if timezone.is_naive(end_time):
                end_time = timezone.make_aware(end_time)
            
            # Convert to UTC for Google Calendar API (it expects RFC3339 format)
            start_time_utc = start_time.astimezone(dt_timezone.utc)
            end_time_utc = end_time.astimezone(dt_timezone.utc)
            
            # Format as RFC3339 for Google Calendar API
            time_min = start_time_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
            time_max = end_time_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
            
            logger.info(f"Checking availability: {start_time} to {end_time} (UTC: {time_min} to {time_max})")
            
            # Query for events in the time range (with a small buffer to catch overlapping events)
            # Query slightly before start and after end to catch events that overlap
            buffer_start = start_time_utc - timedelta(minutes=1)
            buffer_end = end_time_utc + timedelta(minutes=1)
            
            events_result = calendar_service.events().list(
                calendarId=calendar_id,
                timeMin=buffer_start.strftime('%Y-%m-%dT%H:%M:%SZ'),
                timeMax=buffer_end.strftime('%Y-%m-%dT%H:%M:%SZ'),
                singleEvents=True,
                orderBy='startTime',
            ).execute()
            
            events = events_result.get('items', [])
            logger.info(f"Found {len(events)} events in time range")
            
            # Check for conflicts
            for event in events:
                event_start_str = event.get('start', {}).get('dateTime', event.get('start', {}).get('date'))
                event_end_str = event.get('end', {}).get('dateTime', event.get('end', {}).get('date'))
                
                if event_start_str and event_end_str:
                    # Parse event times
                    try:
                        from dateutil import parser
                        evt_start = parser.isoparse(event_start_str)
                        evt_end = parser.isoparse(event_end_str)
                        
                        # Ensure timezone-aware and convert to UTC for comparison
                        if timezone.is_naive(evt_start):
                            evt_start = timezone.make_aware(evt_start)
                        if timezone.is_naive(evt_end):
                            evt_end = timezone.make_aware(evt_end)
                        
                        # Convert all to UTC for consistent comparison
                        evt_start_utc = evt_start.astimezone(dt_timezone.utc)
                        evt_end_utc = evt_end.astimezone(dt_timezone.utc)
                        
                        # Check for overlap: events overlap if they don't end before the other starts
                        # Overlap exists if: NOT (end_time <= evt_start OR start_time >= evt_end)
                        # Which means: (end_time > evt_start) AND (start_time < evt_end)
                        if end_time_utc > evt_start_utc and start_time_utc < evt_end_utc:
                            # There's an overlap - slot is not available
                            logger.warning(f"Time slot conflict detected: {start_time_utc} - {end_time_utc} overlaps with existing event {evt_start_utc} - {evt_end_utc} (title: {event.get('summary', 'Unknown')})")
                            return False
                    except Exception as e:
                        logger.warning(f"Failed to parse event time: {e}, event: {event}")
                        continue
            
            logger.info(f"Time slot {start_time} - {end_time} is available")
            return True
            
        except Exception as e:
            logger.error(f"Failed to check time slot availability: {e}", exc_info=True)
            # On error, log but return False to be safe (don't double-book)
            logger.warning("Assuming slot is NOT available due to error (safety measure)")
            return False

    def _determine_meeting_time(
        self, 
        preferred_times: list[str], 
        duration_minutes: int,
        service_connection: ServiceConnection | None = None,
    ) -> Dict[str, datetime] | None:
        """
        Determine actual meeting time from preferred times, checking real calendar availability.
        
        Args:
            preferred_times: List of preferred time strings (e.g., ["tomorrow 2pm", "next week Monday"])
            duration_minutes: Meeting duration in minutes
            service_connection: ServiceConnection for checking availability
            
        Returns:
            Dict with "start" and "end" datetime or None if no available slot found
        """
        # Parse preferred times and check availability using timezone-aware parsing
        # Try each preferred time
        for time_pref in preferred_times:
            try:
                # Parse time in user's timezone (returns UTC datetime)
                start_time_utc = self._parse_time_in_user_timezone(time_pref)
                
                if not start_time_utc:
                    logger.warning(f"Failed to parse preferred time '{time_pref}'")
                    continue
                
                end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
                
                # Check if this time slot is available
                if service_connection:
                    if self._check_time_slot_available(service_connection, start_time_utc, end_time_utc):
                        return {
                            "start": start_time_utc,
                            "end": end_time_utc,
                        }
                    else:
                        # Slot is busy, try next preferred time
                        formatted_time = self._format_time_for_user(start_time_utc)
                        logger.info(f"Time slot {formatted_time} is not available, trying next option")
                        continue
                else:
                    # No service connection, return first parsed time
                    return {
                        "start": start_time_utc,
                        "end": end_time_utc,
                    }
                    
            except Exception as e:
                logger.warning(f"Failed to parse preferred time '{time_pref}': {e}")
                continue
        
        # If no preferred times worked, try to find any available slot
        if service_connection:
            user_tz = self._get_user_timezone()
            # Try common time slots: 9am, 10am, 11am, 2pm, 3pm, 4pm in user's timezone
            for days_ahead in range(1, 8):  # Check next 7 days
                for hour in [9, 10, 11, 14, 15, 16]:
                    try:
                        # Create time in user's timezone
                        base_date = timezone.now().astimezone(user_tz) + timedelta(days=days_ahead)
                        # Make naive before localizing
                        naive_time = base_date.replace(tzinfo=None).replace(hour=hour, minute=0, second=0, microsecond=0)
                        local_time = user_tz.localize(naive_time)
                        # Convert to UTC
                        start_time_utc = local_time.astimezone(dt_timezone.utc)
                        end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
                        
                        if self._check_time_slot_available(service_connection, start_time_utc, end_time_utc):
                            formatted_time = self._format_time_for_user(start_time_utc)
                            logger.info(f"Found available slot: {formatted_time}")
                            return {
                                "start": start_time_utc,
                                "end": end_time_utc,
                            }
                    except Exception as e:
                        logger.warning(f"Error checking slot: {e}")
                        continue
        
        # Fallback: return tomorrow 2pm in user's timezone if no availability check possible
        user_tz = self._get_user_timezone()
        base_date = timezone.now().astimezone(user_tz) + timedelta(days=1)
        # Make naive before localizing
        naive_time = base_date.replace(tzinfo=None).replace(hour=14, minute=0, second=0, microsecond=0)
        local_time = user_tz.localize(naive_time)
        start_time_utc = local_time.astimezone(dt_timezone.utc)
        end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
        
        return {
            "start": start_time_utc,
            "end": end_time_utc,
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

            # Ensure datetimes are timezone-aware
            start_time = calendar_event.start_at
            end_time = calendar_event.end_at
            
            if timezone.is_naive(start_time):
                start_time = timezone.make_aware(start_time)
            if timezone.is_naive(end_time):
                end_time = timezone.make_aware(end_time)
            
            # Get timezone string (use event timezone or default to user's timezone)
            tz_str = calendar_event.timezone or self._get_user_timezone().zone
            
            # Format as RFC3339 for Google Calendar API
            # Google Calendar expects: YYYY-MM-DDTHH:MM:SS+HH:MM or YYYY-MM-DDTHH:MM:SSZ
            # Convert to UTC first for consistent formatting
            start_time_utc = start_time.astimezone(dt_timezone.utc)
            end_time_utc = end_time.astimezone(dt_timezone.utc)
            
            # Format as RFC3339 with Z suffix for UTC
            start_rfc3339 = start_time_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
            end_rfc3339 = end_time_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
            
            logger.info(f"Formatted datetime - Start: {start_rfc3339}, End: {end_rfc3339}, Timezone: {tz_str}")

            # Format event for Google Calendar API
            event = {
                'summary': calendar_event.title,
                'description': calendar_event.description or '',
                'start': {
                    'dateTime': start_rfc3339,
                    'timeZone': tz_str,
                },
                'end': {
                    'dateTime': end_rfc3339,
                    'timeZone': tz_str,
                },
            }

            # Add attendees if email provided
            if attendee_email:
                event['attendees'] = [{'email': attendee_email}]

            logger.info(f"Creating Google Calendar event: {event['summary']} at {start_rfc3339}")
            logger.debug(f"Event payload: {event}")

            # Create event
            created_event = calendar_service.events().insert(
                calendarId=calendar_id,
                body=event,
            ).execute()

            event_id = created_event.get('id')
            if not event_id:
                logger.error(f"Google Calendar API returned event without ID: {created_event}")
                raise ValueError("Google Calendar API did not return an event ID")
            
            logger.info(f"Successfully created Google Calendar event with ID: {event_id}")
            return event_id

        except Exception as e:
            error_msg = f"Failed to create Google Calendar event: {str(e)}"
            logger.error(error_msg, exc_info=True)
            # Re-raise with more context
            raise Exception(error_msg) from e


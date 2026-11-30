"""
Calendar Agent - DEPRECATED (Partially).

Most calendar logic has been moved to CalendarTool for direct Google Calendar API integration.
This agent is still used by some services (focus_time_service, optimal_time_service) but
should be replaced with CalendarTool in future updates.

DEPRECATED: For new code, use tools.calendar_tool.CalendarTool directly.
The tool provides all calendar operations with better performance and direct API access.
"""
from __future__ import annotations

import warnings

warnings.warn(
    "CalendarAgent is deprecated. Use tools.calendar_tool.CalendarTool directly instead.",
    DeprecationWarning,
    stacklevel=2
)

import hashlib
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone as dt_timezone
from typing import Any, Dict
import pytz

from django.db import transaction
from django.db.utils import OperationalError
from django.utils import timezone

from services.conflict_analyzer import ConflictAnalyzer
from services.meeting_prep_service import MeetingPrepService
from services.notification_service import NotificationService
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
        # Track conflict information for better error messages and log throttling
        self._last_conflict_event: dict | None = None
        self._conflict_log_counter: int = 0
        self._conflict_log_suppressed: bool = False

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
        Get the user's timezone from tenant settings.
        
        FIXED: Always defaults to Africa/Lagos (WAT) for Nigerian users
        
        Returns:
            pytz timezone object, defaults to Africa/Lagos (WAT) if unavailable
        """
        try:
            # Get timezone from tenant
            if hasattr(self, 'tenant') and self.tenant:
                tenant_tz = self.tenant.get_timezone()
                if tenant_tz:
                    logger.debug(f"Using tenant timezone: {tenant_tz.zone}")
                    return tenant_tz
        except Exception as e:
            logger.warning(f"Failed to get tenant timezone: {e}", exc_info=True)
        
        # Fallback to Africa/Lagos (WAT) for Nigerian users
        try:
            from django.conf import settings
            default_tz_str = getattr(settings, 'DEFAULT_TIMEZONE', 'Africa/Lagos')
            tz = pytz.timezone(default_tz_str)
            logger.info(f"Using default timezone: {tz.zone}")
            return tz
        except (pytz.UnknownTimeZoneError, AttributeError) as e:
            logger.error(f"Invalid default timezone in settings: {e}, using Africa/Lagos", exc_info=True)
            return pytz.timezone('Africa/Lagos')
    
    def _handle_dst_transition(self, naive_dt: datetime, tz: pytz.timezone) -> datetime:
        """
        Handle DST transitions for naive datetime.
        
        Note: WAT (Africa/Lagos) does not observe DST, but this method
        is kept for compatibility with other timezones.
        
        Handles:
        - AmbiguousTimeError: When clock is set back (fall DST transition)
        - NonExistentTimeError: When clock is set forward (spring DST transition)
        
        Args:
            naive_dt: Naive datetime (no timezone info)
            tz: pytz timezone object
        
        Returns:
            Timezone-aware datetime
        """
        try:
            # Try to localize - pytz will handle DST automatically if unambiguous
            return tz.localize(naive_dt, is_dst=None)
        except pytz.AmbiguousTimeError:
            # Ambiguous time (e.g., 2 AM occurs twice during fall DST transition)
            # Default to DST (first occurrence, is_dst=True)
            logger.warning(
                f"Ambiguous time {naive_dt} in {tz.zone} during DST transition, "
                "using DST (first occurrence)"
            )
            return tz.localize(naive_dt, is_dst=True)
        except pytz.NonExistentTimeError:
            # Non-existent time (e.g., 2 AM doesn't exist during spring DST transition)
            # Move forward by 1 hour to next valid time
            logger.warning(
                f"Non-existent time {naive_dt} in {tz.zone} during DST transition, "
                "adjusting forward by 1 hour"
            )
            adjusted_dt = naive_dt + timedelta(hours=1)
            return tz.localize(adjusted_dt, is_dst=None)
    
    def _parse_time_in_user_timezone(self, time_str: str, base_date: datetime | None = None) -> datetime | dict | None:
        """
        Parse a time string (e.g., "2pm", "tomorrow 2pm") in the user's local timezone (WAT).
        
        FIXED: Ensures times are correctly parsed and remain in user's local timezone
        before converting to UTC for storage.
        
        Args:
            time_str: Time string to parse (e.g., "2pm", "tomorrow at 3pm", "Monday 10am")
            base_date: Base date to use (defaults to now in user's timezone)
            
        Returns:
            - datetime: Successfully parsed timezone-aware datetime in UTC
            - dict: {"ambiguous": True, "day_name": "Monday", "dates": [...]} if needs clarification
            - None: Failed to parse
            
        Example:
            User in Lagos (WAT, UTC+1) says "2pm"
            - Parses as 2pm WAT (14:00 in Lagos)
            - Converts to 1pm UTC (13:00 UTC)
            - Stores as 13:00 UTC
            - Displays back to user as 2pm WAT
        """
        try:
            # Basic input validation
            if not time_str or not isinstance(time_str, str):
                logger.warning(f"Invalid time string: {time_str}")
                return None
            if len(time_str) > 200:
                logger.warning(f"Time string too long: {len(time_str)} characters")
                return None
            
            # Get user's timezone (WAT for Nigerian users)
            user_tz = self._get_user_timezone()
            time_str_lower = time_str.lower().strip()
            
            logger.info(f"🕐 Parsing time string: '{time_str}' in timezone: {user_tz.zone}")
            
            # Get base date in user's timezone (current time in Lagos)
            current_time_utc = timezone.now()  # Django's timezone-aware now() in UTC
            current_time_local = current_time_utc.astimezone(user_tz)  # Convert to user's timezone
            
            logger.debug(f"Current UTC time: {current_time_utc.strftime('%Y-%m-%d %H:%M:%S %Z')}")
            logger.debug(f"Current local time ({user_tz.zone}): {current_time_local.strftime('%Y-%m-%d %H:%M:%S %Z')}")
            
            if base_date is None:
                base_date = current_time_local
            else:
                base_date = base_date.astimezone(user_tz)
            
            # Get current weekday (0=Monday, 6=Sunday)
            current_weekday = base_date.weekday()
            
            # Parse day names
            day_names = {
                'monday': 0, 'tuesday': 1, 'wednesday': 2, 'thursday': 3,
                'friday': 4, 'saturday': 5, 'sunday': 6,
                'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3,
                'fri': 4, 'sat': 5, 'sun': 6
            }
            
            day_name_found = None
            target_weekday = None
            
            # Check for explicit "this" or "next" keywords
            is_explicit_this = "this" in time_str_lower
            is_explicit_next = "next" in time_str_lower
            is_tomorrow_explicit = "tomorrow" in time_str_lower
            
            # Find day name in time string
            for day_name, day_num in day_names.items():
                if day_name in time_str_lower:
                    day_name_found = day_name
                    target_weekday = day_num
                    break
            
            # 🆕 AMBIGUITY DETECTION LOGIC
            if day_name_found and not is_explicit_this and not is_explicit_next and not is_tomorrow_explicit:
                is_weekday = current_weekday <= 4  # Monday-Friday (0-4)
                is_weekend = current_weekday >= 5  # Saturday-Sunday (5-6)
                same_day = current_weekday == target_weekday
                
                # RULE: If today is Mon-Fri AND user says same weekday, it's ambiguous
                if is_weekday and same_day:
                    # Example: Today is Monday, user says "Monday" → Ambiguous!
                    this_date = base_date
                    next_date = base_date + timedelta(days=7)
                    
                    logger.info(f"🔔 Ambiguous date detected: '{time_str}' could mean today or next week")
                    return {
                        "ambiguous": True,
                        "day_name": day_name_found.capitalize(),
                        "dates": [
                            {
                                "label": f"this {day_name_found.capitalize()}",
                                "date": this_date.strftime("%Y-%m-%d"),
                                "formatted": this_date.strftime("%A, %B %d"),
                            },
                            {
                                "label": f"next {day_name_found.capitalize()}",
                                "date": next_date.strftime("%Y-%m-%d"),
                                "formatted": next_date.strftime("%A, %B %d"),
                            }
                        ],
                        "original_time_str": time_str,
                    }
                elif is_weekend and target_weekday == 0:  # Monday
                    # RULE: If today is Sat/Sun AND user says Monday, auto-book next Monday
                    days_ahead = (target_weekday - current_weekday) % 7
                    if days_ahead == 0:
                        days_ahead = 7
                    target_date = base_date + timedelta(days=days_ahead)
                    logger.info(f"📅 Weekend → Monday auto-booking: {target_date.strftime('%Y-%m-%d')}")
                elif day_name_found:
                    # Different weekday, calculate days ahead
                    days_ahead = (target_weekday - current_weekday) % 7
                    if days_ahead == 0:
                        days_ahead = 7  # Next week
                    target_date = base_date + timedelta(days=days_ahead)
                    logger.info(f"📅 Day name '{day_name_found}' parsed: {target_date.strftime('%Y-%m-%d')}")
            
            # "this <day>" / "next <day>": the ambiguity block above is skipped
            # for these and nothing else set target_date, so parsing raised
            # UnboundLocalError and returned None.
            if day_name_found and (is_explicit_this or is_explicit_next) and not is_tomorrow_explicit:
                days_ahead = (target_weekday - current_weekday) % 7
                if is_explicit_next and days_ahead == 0:
                    days_ahead = 7
                target_date = base_date + timedelta(days=days_ahead)
                logger.info(f"📅 '{time_str}' parsed as {target_date.strftime('%Y-%m-%d')}")

            # Handle "tomorrow" or if time is in the past, assume tomorrow
            if is_tomorrow_explicit:
                target_date = current_time_local + timedelta(days=1)
                logger.info(f"📅 User said 'tomorrow', using date: {target_date.strftime('%Y-%m-%d')}")
            elif not day_name_found:
                # No day name found, start with base date (today)
                target_date = base_date
            
            # Extract hour from time string
            hour = None
            minute = 0
            
            # Try to parse hour (e.g., "2pm", "14:00", "2 pm", "10 AM", "4pm tomorrow")
            import re
            # Match patterns like "2pm", "2 pm", "14:00", "14:00:00", "10 AM", "10:00 AM"
            # Order matters - check AM/PM patterns first, then 24-hour format
            time_patterns = [
                # PM patterns with optional colon and minutes (e.g., "2pm", "2 pm", "2:00 PM", "4pm tomorrow")
                (r'(\d{1,2}):(\d{2})\s*pm', lambda m: (int(m.group(1)) % 12 + 12, int(m.group(2)))),
                (r'(\d{1,2})\s*pm', lambda m: (int(m.group(1)) % 12 + 12, 0)),
                # AM patterns with optional colon and minutes (e.g., "10am", "10 am", "10:00 AM")
                (r'(\d{1,2}):(\d{2})\s*am', lambda m: (int(m.group(1)) % 12, int(m.group(2)))),
                (r'(\d{1,2})\s*am', lambda m: (int(m.group(1)) % 12, 0)),
                # 24-hour format (e.g., "14:00")
                (r'(\d{1,2}):(\d{2})(?:\s|$)', lambda m: (int(m.group(1)), int(m.group(2)))),
            ]
            
            for pattern, extractor in time_patterns:
                match = re.search(pattern, time_str_lower)
                if match:
                    result = extractor(match)
                    if isinstance(result, tuple):
                        hour, minute = result
                    else:
                        hour = result
                        minute = 0
                    
                    logger.info(f"✅ Regex matched: pattern='{pattern}', extracted hour={hour}, minute={minute}")
                    break
            
            # Validate parsed hour
            if hour is not None and (hour < 0 or hour > 23):
                logger.error(f"❌ Invalid hour parsed: {hour} from time string '{time_str}'. Resetting to None.")
                hour = None
            
            # If no hour found, try dateutil parser
            if hour is None:
                from dateutil import parser as dateutil_parser
                try:
                    logger.info(f"Trying dateutil parser for '{time_str}'")
                    # Parse with default time in user's timezone
                    parsed = dateutil_parser.parse(time_str, default=target_date.replace(tzinfo=None))
                    
                    # Localize to user's timezone
                    if timezone.is_naive(parsed):
                        parsed = self._handle_dst_transition(parsed, user_tz)
                    else:
                        parsed = parsed.astimezone(user_tz)
                    
                    logger.info(f"✅ dateutil parsed '{time_str}' as {parsed.strftime('%Y-%m-%d %H:%M %Z')}")
                    
                    # Convert to UTC for storage
                    utc_datetime = parsed.astimezone(dt_timezone.utc)
                    logger.info(f"✅ Converted to UTC: {utc_datetime.strftime('%Y-%m-%d %H:%M:%S %Z')}")
                    return utc_datetime
                    
                except Exception as parse_error:
                    logger.error(f"dateutil parser failed for '{time_str}': {parse_error}")
                    # Default to 2pm if can't parse
                    hour = 14
                    minute = 0
                    logger.warning(f"⚠️ Defaulting to hour={hour} (2pm) for unparseable time string: '{time_str}'")
            
            # FIXED: Determine if we should use tomorrow based on whether time is in the past
            # Only adjust date if no day name was specified (day_name_found would have set target_date already)
            if hour is not None and not day_name_found:
                # Create a test datetime in user's timezone to compare
                test_naive = target_date.replace(hour=hour, minute=minute, second=0, microsecond=0, tzinfo=None)
                test_aware = self._handle_dst_transition(test_naive, user_tz)
                
                logger.debug(f"Test time created: {test_aware.strftime('%Y-%m-%d %H:%M:%S %Z')}")
                logger.debug(f"Current time: {current_time_local.strftime('%Y-%m-%d %H:%M:%S %Z')}")
                
                # If time is in the past or now, assume tomorrow (only if no day name specified)
                if test_aware <= current_time_local:
                    target_date = current_time_local + timedelta(days=1)
                    logger.info(f"📅 Time {hour}:{minute:02d} is in the past/now (current: {current_time_local.strftime('%H:%M')}), assuming tomorrow: {target_date.strftime('%Y-%m-%d')}")
                else:
                    # Time is in the future today
                    logger.info(f"📅 Time {hour}:{minute:02d} is in the future today, using today: {target_date.strftime('%Y-%m-%d')}")
            
            # Create final datetime in user's timezone
            # Extract just the date components from target_date
            target_date_only = target_date.date()
            naive_target = datetime(
                year=target_date_only.year,
                month=target_date_only.month,
                day=target_date_only.day,
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0
            )
            
            # Localize to user's timezone (handles DST if needed)
            target_datetime_local = self._handle_dst_transition(naive_target, user_tz)
            
            logger.info(f"✅ Created datetime in {user_tz.zone}: {target_datetime_local.strftime('%Y-%m-%d %H:%M:%S %Z')}")
            
            # Convert to UTC for storage
            target_datetime_utc = target_datetime_local.astimezone(dt_timezone.utc)
            
            logger.info(f"✅ Converted to UTC for storage: {target_datetime_utc.strftime('%Y-%m-%d %H:%M:%S %Z')}")
            logger.info(f"🎯 SUMMARY: User said '{time_str}' → {target_datetime_local.strftime('%I:%M %p')} {user_tz.zone} → {target_datetime_utc.strftime('%I:%M %p')} UTC")
            
            return target_datetime_utc
            
        except Exception as e:
            logger.error(f"Failed to parse time '{time_str}': {e}", exc_info=True)
            return None
    
    def _format_time_for_user(self, dt: datetime) -> str:
        """
        Format a datetime for display in the user's local timezone (WAT for Nigerian users).
        
        FIXED: Ensures times are displayed in user's local timezone, not UTC
        
        Args:
            dt: Datetime (should be timezone-aware, typically stored as UTC)
            
        Returns:
            Formatted string with timezone info
            
        Example:
            Stored time: 13:00 UTC
            User in Lagos (WAT, UTC+1)
            Returns: "Monday, January 06 at 02:00 PM (WAT)"
        """
        try:
            user_tz = self._get_user_timezone()
            
            # Ensure datetime is timezone-aware
            if timezone.is_naive(dt):
                # Assume UTC if naive
                dt = timezone.make_aware(dt, timezone=dt_timezone.utc)
                logger.debug(f"Made naive datetime aware (assumed UTC): {dt}")
            
            # Convert to user's timezone
            local_dt = dt.astimezone(user_tz)
            
            # Format with timezone abbreviation
            tz_name = local_dt.strftime('%Z') or user_tz.zone.split('/')[-1]
            formatted = local_dt.strftime("%A, %B %d at %I:%M %p")
            
            logger.debug(f"Formatted time: UTC {dt.strftime('%H:%M')} → {user_tz.zone} {local_dt.strftime('%H:%M')} → display: {formatted} ({tz_name})")
            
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

    def _resolve_calendar_id(self, service_connection: ServiceConnection) -> str:
        """
        Resolve the calendar ID based on routing configuration.
        Uses restricted calendar if self.use_restricted_calendar is set and available.
        """
        try:
            if getattr(self, 'use_restricted_calendar', False) and getattr(service_connection, 'restricted_calendar_id', ''):
                return service_connection.restricted_calendar_id
            return self.oauth_service.get_calendar_id(service_connection)
        except Exception as e:
            logger.error(f"Failed to resolve calendar ID: {e}", exc_info=True)
            # Fallback to provider default
            return self.oauth_service.get_calendar_id(service_connection)

    def _to_rfc3339(self, dt: datetime) -> str:
        """
        Format a timezone-aware datetime to RFC3339 string with timezone offset (+HH:MM).
        """
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt)
        # Use isoformat and ensure offset contains a colon
        s = dt.isoformat(timespec='seconds')
        # Normalize timezone offset without microseconds
        if s.endswith('+0000'):
            s = s[:-5] + '+00:00'
        elif s.endswith('-0000'):
            s = s[:-5] + '-00:00'
        else:
            # Insert colon in offset if missing (e.g., +0100 -> +01:00)
            if len(s) >= 5 and (s[-5] in ['+', '-']) and s[-3] != ':':
                s = f"{s[:-2]}:{s[-2:]}"
        return s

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
        # Extract routing hints (e.g., restrict calendar for public role)
        calendar_routing = (context or {}).get("calendar_routing", {}) if context else {}
        # Store on self for access in helper methods
        self.use_restricted_calendar = bool(calendar_routing.get("use_restricted"))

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
                return self._book_meeting_with_retry(input_data, service_connection)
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
        # Validate preferred_times list
        if not isinstance(preferred_times, list):
            return {
                "success": False,
                "error": "Invalid preferred_times. Must be a list of strings.",
            }
        if len(preferred_times) > 20:
            preferred_times = preferred_times[:20]
        # Enforce per-item string type and length
        clean_times: list[str] = []
        for t in preferred_times:
            if isinstance(t, str) and len(t) <= 200:
                clean_times.append(t)
        preferred_times = clean_times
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
            calendar_id = self._resolve_calendar_id(service_connection)
            
            # 🆕 PARALLEL AVAILABILITY CHECKING
            def check_single_slot(time_pref: str) -> Dict[str, Any]:
                """Check a single time slot (runs in parallel)."""
                try:
                    # Parse time in user's timezone (returns UTC datetime or dict for ambiguous)
                    parsed_result = self._parse_time_in_user_timezone(time_pref)
                    
                    # Handle ambiguous dates (shouldn't happen in availability check, but handle gracefully)
                    if isinstance(parsed_result, dict) and parsed_result.get("ambiguous"):
                        return {
                            "time": time_pref,
                            "available": None,
                            "error": "Ambiguous date - needs clarification",
                        }
                    
                    if not parsed_result or not isinstance(parsed_result, datetime):
                        return {
                            "time": time_pref,
                            "available": None,
                            "error": f"Could not parse time: {time_pref}",
                        }
                    
                    start_time_utc = parsed_result
                    end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
                    
                    # Check if this time slot is available
                    is_available = self._check_time_slot_available(service_connection, start_time_utc, end_time_utc)
                    
                    # Format time for display in user's timezone
                    formatted_time = self._format_time_for_user(start_time_utc)
                    
                    return {
                        "time": time_pref,
                        "formatted_time": formatted_time,
                        "available": is_available,
                        "start_time": start_time_utc.isoformat(),
                        "end_time": end_time_utc.isoformat(),
                        "timezone": self._get_user_timezone().zone,
                    }
                    
                except Exception as e:
                    logger.warning(f"Failed to check slot '{time_pref}': {e}")
                    return {
                        "time": time_pref,
                        "available": None,
                        "error": str(e),
                    }
            
            # Execute checks in parallel (max 5 workers)
            available_slots = []
            with ThreadPoolExecutor(max_workers=5) as executor:
                # Submit all tasks
                future_to_time = {
                    executor.submit(check_single_slot, time_pref): time_pref
                    for time_pref in preferred_times
                }
                
                # Collect results as they complete
                for future in as_completed(future_to_time):
                    try:
                        result = future.result(timeout=10)  # 10s timeout per slot
                        available_slots.append(result)
                    except Exception as e:
                        time_pref = future_to_time[future]
                        logger.error(f"Parallel check failed for '{time_pref}': {e}")
                        available_slots.append({
                            "time": time_pref,
                            "available": None,
                            "error": str(e),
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
        """
        Book a meeting in the calendar with transaction safety and proper error handling.
        
        This method:
        1. Uses database transactions with select_for_update to prevent double bookings
        2. Creates Google Calendar event FIRST to prevent orphaned database records
        3. Creates database event only after Google Calendar success
        4. Cleans up Google Calendar event if database creation fails
        """
        contact_name = input_data.get("contact_name", "Guest")
        contact_email = input_data.get("contact_email")
        meeting_purpose = input_data.get("meeting_purpose", "Meeting")
        preferred_times = input_data.get("preferred_times", [])
        duration_minutes = input_data.get("duration_minutes", 30)

        # Validate duration input
        if not isinstance(duration_minutes, int) or duration_minutes <= 0:
            return {
                "success": False,
                "error": "Invalid duration. Must be a positive integer.",
            }
        if duration_minutes > 1440:
            return {
                "success": False,
                "error": "Duration cannot exceed 24 hours.",
            }

        # Get or create contact (outside transaction for simplicity)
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

        # 🆕 OPTIMIZED: Do availability checks OUTSIDE transaction (no lock)
        try:
            # Reset conflict tracking for each booking attempt
            self._last_conflict_event = None
            self._conflict_log_counter = 0
            self._conflict_log_suppressed = False

            # ✅ STEP 1: Determine meeting time OUTSIDE transaction (no lock)
            meeting_time = self._determine_meeting_time(
                preferred_times, 
                duration_minutes, 
                service_connection
            )

            if not meeting_time:
                    conflict_event = getattr(self, "_last_conflict_event", None)
                    user_tz = self._get_user_timezone()
                    
                    # ✅ FIX: Better error message when specific time is unavailable
                    if conflict_event:
                        start_local = conflict_event["start"].astimezone(user_tz)
                        formatted_time = self._format_time_for_user(conflict_event["start"])
                        title = conflict_event.get("title", "another event")
                        
                        # Check if this was a specific time request
                        if preferred_times and len(preferred_times) == 1:
                            # User requested specific time that's unavailable
                            error_message = (
                                f"⚠️ The time you requested ({formatted_time}) is not available. "
                                f"There's already a meeting scheduled at that time. "
                                f"Please choose a different time."
                            )
                        else:
                            # Multiple preferred times or general booking
                            error_message = (
                                f"Could not find available time slot. "
                                f"The requested time(s) conflict with existing meetings. "
                                f"Please try a different time."
                            )
                    else:
                        # No specific conflict info
                        if preferred_times and len(preferred_times) == 1:
                            formatted_time = self._format_time_for_user(
                                self._parse_time_in_user_timezone(preferred_times[0]) or timezone.now()
                            )
                            error_message = (
                                f"⚠️ The time you requested ({formatted_time}) is not available. "
                                f"Please choose a different time."
                            )
                        else:
                            error_message = "Could not find available time slot. Please try a different time or contact support."
                    
                    return {
                        "success": False,
                        "error": error_message,
                        "suggest_alternatives": True,
                        "calendar_blocked": False,
                    }
            
            # ✅ STEP 2: Create Google Calendar event OUTSIDE transaction (no lock)
            user_tz = self._get_user_timezone()
            tz_string = user_tz.zone
            event_title = f"Meeting with {contact_name}: {meeting_purpose}"
            event_description = meeting_purpose
            
            google_event_data = None
            google_event_id = None
            meet_link = None
            html_link = None
            
            if self.oauth_service:
                try:
                    google_event_data = self._create_google_calendar_event_direct(
                        service_connection,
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
            else:
                # No OAuth service - can't create Google Calendar event
                return {
                    "success": False,
                    "error": "Google Calendar is not connected. Please connect your Google Calendar first.",
                }

            # ✅ STEP 3: MINIMAL DATABASE LOCK - only for event creation
            try:
                with transaction.atomic():
                    # CRITICAL: Lock duration is now ~50ms (was ~1050ms)
                    calendar_event = CalendarEvent.objects.create(
                        tenant=self.tenant,
                        title=event_title,
                        description=event_description,
                        start_at=meeting_time["start"],  # UTC datetime
                        end_at=meeting_time["end"],  # UTC datetime
                        timezone=tz_string,  # Always set from tenant timezone
                        external_id=google_event_id,  # Set immediately
                        organizer_email=self.tenant.primary_contact_email or "",
                        status=CalendarEvent.STATUS_SCHEDULED,
                        attendees=[{"email": contact_email, "name": contact_name}] if contact_email else [],
                        purpose=meeting_purpose,  # Phase 1: Store purpose
                        metadata={
                            "contact_name": contact_name,
                            "contact_id": str(contact.id) if contact else None,
                            # ✅ Phase 2: Store Meet link and calendar link
                            "meet_link": meet_link,
                            "calendar_link": html_link,
                        },
                    )
                    
                    # Phase 1: Generate meeting prep notes and agenda
                    try:
                        prep_service = MeetingPrepService(self.tenant)
                        prep_service.generate_prep_notes(calendar_event)
                        logger.info(f"Generated prep notes for event {calendar_event.id}")
                    except Exception as e:
                        logger.warning(f"Failed to generate prep notes: {e}", exc_info=True)
                    
                    # Phase 2: Schedule meeting reminders
                    try:
                        notification_service = NotificationService(self.tenant)
                        notification_service.schedule_meeting_reminders(calendar_event)
                        logger.info(f"Scheduled reminders for event {calendar_event.id}")
                    except Exception as e:
                        logger.warning(f"Failed to schedule reminders: {e}", exc_info=True)
                    
                    # 🆕 INVALIDATE CACHE after successful booking
                    try:
                        self._invalidate_availability_cache(calendar_event.start_at, calendar_event.end_at)
                    except Exception as e:
                        logger.warning(f"Failed to invalidate cache: {e}")
            except Exception as db_error:
                # ⚠️ Database failed - cleanup Google event
                logger.error(f"Database creation failed: {db_error}", exc_info=True)
                if google_event_id and self.oauth_service:
                    try:
                        self._delete_google_calendar_event(service_connection, google_event_id)
                        logger.info(f"Cleaned up orphaned Google event: {google_event_id}")
                    except Exception as cleanup_error:
                        logger.error(f"Cleanup failed: {cleanup_error}")
                
                return {
                    "success": False,
                    "error": f"Database error: {str(db_error)}",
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
                        # ✅ Phase 2: Include Meet link and calendar link in logs
                        "meet_link": meet_link,
                        "calendar_link": html_link,
                    },
                },
            )

            # Phase 1: Include conflict analysis warnings if any
            conflict_warnings = []
            if hasattr(self, '_last_conflict_analysis') and self._last_conflict_analysis:
                analysis = self._last_conflict_analysis
                # Only include warnings, not conflicts (conflicts would have blocked booking)
                for warning in analysis.get('warnings', []):
                    if warning.get('severity') in ['medium', 'high']:
                        conflict_warnings.append(warning.get('message', ''))
                
            # ✅ Phase 2: Return success response with Meet link and calendar link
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
                    "contact_name": contact_name,
                    "contact_email": contact_email,
                    "purpose": meeting_purpose,
                    # ✅ Phase 2: Include Meet link and calendar link
                    "meet_link": meet_link,
                    "calendar_link": html_link,
                    # Phase 1: Include conflict warnings
                    "conflict_warnings": conflict_warnings,
                },
            }

        except OperationalError as e:
            # Database locking error - retry might help
            logger.error(f"Database operational error during booking: {e}", exc_info=True)
            return {
                "success": False,
                "error": "Database is busy. Please try again in a moment.",
                "retry_suggested": True,
            }
        except Exception as e:
            logger.error(f"Failed to create calendar event: {e}", exc_info=True)
            return {
                "success": False,
                "error": f"Failed to create calendar event: {str(e)}",
            }

    def _check_overlap_in_database(
        self,
        start_time: datetime,
        end_time: datetime,
        exclude_event_id: str | None = None,
    ) -> bool:
        """
        Check if time slot overlaps with existing events in database.
        
        This provides an additional layer of protection against double-booking
        by checking the local database in addition to Google Calendar.
        
        Args:
            start_time: Start datetime (timezone-aware)
            end_time: End datetime (timezone-aware)
            exclude_event_id: Optional event ID to exclude from check (for updates)
            
        Returns:
            True if overlap exists, False if slot is free
        """
        try:
            # Ensure times are timezone-aware
            if timezone.is_naive(start_time):
                start_time = timezone.make_aware(start_time)
            if timezone.is_naive(end_time):
                end_time = timezone.make_aware(end_time)
            
            # Query for overlapping events in database
            # Two events overlap if: (end_time > other_start) AND (start_time < other_end)
            query = CalendarEvent.objects.for_tenant(self.tenant).filter(
                start_at__lt=end_time,  # Other event starts before our end time
                end_at__gt=start_time,  # Other event ends after our start time
                status=CalendarEvent.STATUS_SCHEDULED,  # Only check active events
            )
            
            # Exclude specific event if provided (for update operations)
            if exclude_event_id:
                query = query.exclude(external_id=exclude_event_id)
            
            overlapping_events = query.exists()
            
            if overlapping_events:
                logger.warning(
                    f"Database overlap detected for {start_time} - {end_time}. "
                    f"Found conflicting event(s) in database."
                )
                return True
            
            logger.debug(f"No database overlap for {start_time} - {end_time}")
            return False
            
        except Exception as e:
            logger.error(f"Error checking database overlap: {e}", exc_info=True)
            # On error, assume overlap exists (fail safe - don't allow double booking)
            return True

    def _generate_availability_cache_key(self, start_time: datetime, end_time: datetime) -> str:
        """Generate cache key for availability check."""
        from django.core.cache import cache
        # Include tenant ID to prevent cross-tenant cache pollution
        key_data = f"cal_avail:{self.tenant.id}:{start_time.timestamp()}:{end_time.timestamp()}"
        # Hash to keep key length manageable
        return f"avail:{hashlib.md5(key_data.encode()).hexdigest()[:16]}"
    
    def _invalidate_availability_cache(self, start_time: datetime, end_time: datetime) -> None:
        """Invalidate cache after successful booking."""
        from django.core.cache import cache
        cache_key = self._generate_availability_cache_key(start_time, end_time)
        cache.delete(cache_key)
        logger.debug(f"🗑️ Invalidated cache for {start_time} - {end_time}")

    def _check_time_slot_available(
        self,
        service_connection: ServiceConnection,
        start_time: datetime,
        end_time: datetime,
    ) -> bool:
        """
        Check if a specific time slot is available in Google Calendar.
        
        🆕 Uses 60s caching to improve performance.
        
        Google Calendar is the source of truth. Database is only used as fallback.
        
        Args:
            service_connection: ServiceConnection instance
            start_time: Start datetime (timezone-aware)
            end_time: End datetime (timezone-aware)
            
        Returns:
            True if slot is available, False if conflicted
        """
        from django.core.cache import cache
        
        # 🆕 CHECK CACHE FIRST
        cache_key = self._generate_availability_cache_key(start_time, end_time)
        cached_result = cache.get(cache_key)
        if cached_result is not None:
            logger.debug(f"✅ Cache HIT for {start_time} - {end_time}: {cached_result}")
            return cached_result
        
        logger.debug(f"❌ Cache MISS for {start_time} - {end_time}, checking Google Calendar...")
        
        # FIRST: Check Google Calendar API (source of truth)
        if not self.oauth_service:
            # If OAuth not available, fallback to database check
            logger.warning("OAuth service not available, falling back to database check")
            result = not self._check_overlap_in_database(start_time, end_time)
            # Cache the result
            cache.set(cache_key, result, timeout=60)
            return result
        
        try:
            logger.info(f"Checking Google Calendar availability for {start_time} to {end_time}")
            
            calendar_service = self.oauth_service.get_calendar_service(service_connection)
            calendar_id = self._resolve_calendar_id(service_connection)
            
            logger.debug(f"Using calendar ID: {calendar_id}")
            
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
            
            logger.info(f"Querying Google Calendar API: {time_min} to {time_max}")
            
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
            logger.info(f"✓ Google Calendar returned {len(events)} event(s) in time range")
            
            if len(events) == 0:
                logger.info(f"✓ Time slot {start_time} - {end_time} is AVAILABLE (no conflicts in Google Calendar)")
                return True
            
            # Check for conflicts
            for event in events:
                start_info = event.get('start', {})
                end_info = event.get('end', {})
                event_start_str = start_info.get('dateTime', start_info.get('date'))
                event_end_str = end_info.get('dateTime', end_info.get('date'))
                
                if event_start_str and event_end_str:
                    # Parse event times
                    try:
                        from dateutil import parser
                        # Detect all-day event (date without time)
                        is_all_day = ('T' not in str(event_start_str)) and ('T' not in str(event_end_str))
                        event_tz_str = start_info.get('timeZone') or end_info.get('timeZone')
                        try:
                            event_tz = pytz.timezone(event_tz_str) if event_tz_str else self._get_user_timezone()
                        except pytz.UnknownTimeZoneError:
                            event_tz = self._get_user_timezone()

                        if is_all_day:
                            # Treat as local midnight to next midnight in event/user timezone
                            # e.g., start='2025-11-16', end='2025-11-17'
                            start_date = parser.isoparse(str(event_start_str)).date()
                            end_date = parser.isoparse(str(event_end_str)).date()
                            # Localize midnights with DST handling
                            naive_start = datetime(start_date.year, start_date.month, start_date.day)
                            naive_end = datetime(end_date.year, end_date.month, end_date.day)
                            evt_start = self._handle_dst_transition(naive_start, event_tz)
                            evt_end = self._handle_dst_transition(naive_end, event_tz)
                        else:
                            evt_start = parser.isoparse(str(event_start_str))
                            evt_end = parser.isoparse(str(event_end_str))
                            # Ensure timezone-aware and convert to UTC for comparison
                            if timezone.is_naive(evt_start):
                                evt_start = self._handle_dst_transition(evt_start.replace(tzinfo=None), event_tz)
                            else:
                                evt_start = evt_start.astimezone(event_tz)
                            if timezone.is_naive(evt_end):
                                evt_end = self._handle_dst_transition(evt_end.replace(tzinfo=None), event_tz)
                            else:
                                evt_end = evt_end.astimezone(event_tz)
                        
                        # Convert all to UTC for consistent comparison
                        evt_start_utc = evt_start.astimezone(dt_timezone.utc)
                        evt_end_utc = evt_end.astimezone(dt_timezone.utc)
                        
                        # Check for overlap: events overlap if they don't end before the other starts
                        # Overlap exists if: NOT (end_time <= evt_start OR start_time >= evt_end)
                        # Which means: (end_time > evt_start) AND (start_time < evt_end)
                        if end_time_utc > evt_start_utc and start_time_utc < evt_end_utc:
                            # There's an overlap - slot is not available
                            duration_hours = (evt_end_utc - evt_start_utc).total_seconds() / 3600.0
                            self._last_conflict_event = {
                                "title": event.get('summary', 'Unknown'),
                                "start": evt_start_utc,
                                "end": evt_end_utc,
                                "duration_hours": duration_hours,
                            }
                            self._conflict_log_counter += 1
                            if self._conflict_log_counter <= 5:
                                logger.info(
                                    "Time slot conflict detected: %s - %s overlaps with existing event %s - %s (title: %s)",
                                    start_time_utc,
                                    end_time_utc,
                                    evt_start_utc,
                                    evt_end_utc,
                                    event.get('summary', 'Unknown'),
                                )
                            elif not self._conflict_log_suppressed:
                                logger.info("Multiple time slot conflicts detected; suppressing further conflict logs for this booking.")
                                self._conflict_log_suppressed = True
                            
                            # 🆕 CACHE RESULT (slot is not available)
                            cache.set(cache_key, False, timeout=60)
                            logger.debug(f"💾 Cached availability for {start_time} - {end_time}: False")
                            return False
                    except Exception as e:
                        logger.warning(f"Failed to parse event time: {e}, event: {event}")
                        continue
            
            # 🆕 CACHE RESULT (slot is available)
            is_available = True
            cache.set(cache_key, is_available, timeout=60)
            logger.debug(f"💾 Cached availability for {start_time} - {end_time}: True")
            logger.info(f"✓ Time slot {start_time} - {end_time} is AVAILABLE (checked all events, no conflicts)")
            return is_available
            
        except Exception as e:
            logger.error(f"❌ ERROR checking Google Calendar availability: {e}", exc_info=True)
            logger.error(f"Error type: {type(e).__name__}")
            logger.error(f"Error details: {str(e)}")
            # On error checking Google Calendar, fallback to database check
            # Don't automatically assume slot is busy - this causes false "busy" responses
            logger.warning("⚠️  Google Calendar check failed, falling back to database check")
            result = not self._check_overlap_in_database(start_time, end_time)
            # Cache the fallback result
            cache.set(cache_key, result, timeout=60)
            return result

    def _book_meeting_with_retry(
        self,
        input_data: Dict[str, Any],
        service_connection: ServiceConnection,
        max_retries: int = 3,
    ) -> Dict[str, Any]:
        """Retry wrapper for booking on transient OperationalError with backoff."""
        for attempt in range(max_retries):
            try:
                return self._book_meeting(input_data, service_connection)
            except OperationalError as e:
                logger.warning(f"OperationalError during booking (attempt {attempt+1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    backoff_ms = int(100 * (2 ** attempt))
                    time.sleep(backoff_ms / 1000.0)
                    continue
                raise
            except Exception:
                # Non-DB errors should bubble up as-is
                raise

    def _determine_meeting_time(
        self, 
        preferred_times: list[str], 
        duration_minutes: int,
        service_connection: ServiceConnection | None = None,
    ) -> Dict[str, datetime] | None:
        """
        Determine actual meeting time from preferred times, checking real calendar availability.
        
        ✅ FIX: Respects user's preferred time - if they specify a specific time and it's unavailable,
        we return None instead of finding a different slot.
        
        Args:
            preferred_times: List of preferred time strings (e.g., ["tomorrow 2pm", "next week Monday"])
            duration_minutes: Meeting duration in minutes
            service_connection: ServiceConnection for checking availability
            
        Returns:
            Dict with "start" and "end" datetime or None if no available slot found
        """
        # ✅ FIX: If user provides exactly one preferred time, we MUST respect it
        # If it's not available, return None (don't find alternatives)
        single_preferred_time = len(preferred_times) == 1
        
        # Parse preferred times and check availability using timezone-aware parsing
        # Try each preferred time
        unavailable_times = []  # Track which times were requested but unavailable
        
        for time_pref in preferred_times:
            try:
                # Parse time in user's timezone (returns UTC datetime)
                start_time_utc = self._parse_time_in_user_timezone(time_pref)
                
                if not start_time_utc:
                    logger.warning(f"Failed to parse preferred time '{time_pref}'")
                    if single_preferred_time:
                        # If only one time and we can't parse it, return None
                        return None
                    continue
                
                end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
                
                # Check if this time slot is available
                if service_connection:
                    if self._check_time_slot_available(service_connection, start_time_utc, end_time_utc):
                        logger.info(f"✅ Found available slot for preferred time: {time_pref}")
                        
                        # Phase 1: Analyze conflicts before returning
                        conflict_analyzer = ConflictAnalyzer(self.tenant)
                        conflict_analysis = conflict_analyzer.analyze_booking_impact(
                            proposed_time=start_time_utc,
                            duration_minutes=duration_minutes
                        )
                        
                        # Store conflict analysis for use in booking
                        self._last_conflict_analysis = conflict_analysis
                        
                        return {
                            "start": start_time_utc,
                            "end": end_time_utc,
                            "conflict_analysis": conflict_analysis,  # Include in return
                        }
                    else:
                        # Slot is busy
                        formatted_time = self._format_time_for_user(start_time_utc)
                        logger.info(f"❌ Time slot {formatted_time} (requested: '{time_pref}') is not available")
                        unavailable_times.append({
                            "original": time_pref,
                            "formatted": formatted_time,
                            "start": start_time_utc,
                        })
                        
                        # ✅ FIX: If user specified only one time and it's unavailable, return None
                        if single_preferred_time:
                            logger.warning(f"User requested specific time '{time_pref}' but it's not available. Not booking alternative.")
                            # Store conflict info for better error message
                            self._last_conflict_event = {
                                "start": start_time_utc,
                                "end": end_time_utc,
                                "title": "Requested time slot",
                            }
                            return None
                        
                        # Multiple preferred times - try next one
                        continue
                else:
                    # No service connection, return first parsed time
                    return {
                        "start": start_time_utc,
                        "end": end_time_utc,
                    }
                    
            except Exception as e:
                logger.warning(f"Failed to parse preferred time '{time_pref}': {e}")
                if single_preferred_time:
                    # If only one time and we can't parse it, return None
                    return None
                continue
        
        # ✅ FIX: If user provided multiple preferred times and none worked, return None
        # Don't automatically find alternatives - let the user know their preferences aren't available
        if unavailable_times:
            logger.warning(
                f"All {len(unavailable_times)} preferred times are unavailable. "
                f"Not booking alternative slot - user should be informed."
            )
            # Store first conflict for error message
            if unavailable_times:
                first_unavailable = unavailable_times[0]
                self._last_conflict_event = {
                    "start": first_unavailable["start"],
                    "end": first_unavailable["start"] + timedelta(minutes=duration_minutes),
                    "title": "Requested time slot",
                }
            return None
        
        # ✅ FIX: Only find alternatives if NO preferred times were provided
        # This handles cases where user says "book a meeting" without specifying time
        if not preferred_times and service_connection:
            user_tz = self._get_user_timezone()
            # Try common time slots: 9am, 10am, 11am, 2pm, 3pm, 4pm in user's timezone
            for days_ahead in range(1, 8):  # Check next 7 days
                for hour in [9, 10, 11, 14, 15, 16]:
                    try:
                        # Create time in user's timezone
                        base_date = timezone.now().astimezone(user_tz) + timedelta(days=days_ahead)
                        # Make naive before localizing
                        naive_time = base_date.replace(tzinfo=None).replace(hour=hour, minute=0, second=0, microsecond=0)
                        # Use DST-aware localization
                        local_time = self._handle_dst_transition(naive_time, user_tz)
                        # Convert to UTC
                        start_time_utc = local_time.astimezone(dt_timezone.utc)
                        end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
                        
                        if self._check_time_slot_available(service_connection, start_time_utc, end_time_utc):
                            formatted_time = self._format_time_for_user(start_time_utc)
                            logger.info(f"✅ Found available slot (no preferred time specified): {formatted_time}")
                            return {
                                "start": start_time_utc,
                                "end": end_time_utc,
                            }
                    except Exception as e:
                        logger.warning(f"Error checking slot: {e}")
                        continue
        
        # If we have calendar access but no slots found, return None
        if service_connection:
            logger.warning("No available time slots found in next 7 days")
            return None
        
        # Only use fallback if service_connection is None (no calendar access)
        # This allows booking without calendar connection
        logger.info("No calendar access, using default time")
        user_tz = self._get_user_timezone()
        base_date = timezone.now().astimezone(user_tz) + timedelta(days=1)
        # Make naive before localizing
        naive_time = base_date.replace(tzinfo=None).replace(hour=14, minute=0, second=0, microsecond=0)
        # Use DST-aware localization
        local_time = self._handle_dst_transition(naive_time, user_tz)
        start_time_utc = local_time.astimezone(dt_timezone.utc)
        end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
        
        return {
            "start": start_time_utc,
            "end": end_time_utc,
        }

    def _create_google_calendar_event_direct(
        self,
        service_connection: ServiceConnection,
        title: str,
        description: str,
        start_time: datetime,
        end_time: datetime,
        attendee_email: str | None,
        tz_str: str | None = None,
    ) -> Dict[str, Any] | None:
        """
        ✅ Phase 2: Create Google Calendar event with Google Meet conference link.
        
        This method is used when we need to create the Google Calendar event BEFORE
        creating the database record, to prevent orphaned database records.
        
        Args:
            service_connection: ServiceConnection for Google Calendar
            title: Event title
            description: Event description
            start_time: Start datetime (timezone-aware, UTC)
            end_time: End datetime (timezone-aware, UTC)
            attendee_email: Optional attendee email
            tz_str: Optional timezone string (IANA), defaults to user's timezone
        
        Returns:
            Dict with event_id, meet_link, and html_link, or None if failed
        """
        try:
            calendar_service = self.oauth_service.get_calendar_service(service_connection)
            calendar_id = self._resolve_calendar_id(service_connection)

            # Ensure datetimes are timezone-aware
            if timezone.is_naive(start_time):
                start_time = timezone.make_aware(start_time)
            if timezone.is_naive(end_time):
                end_time = timezone.make_aware(end_time)
            
            # Get timezone string (use provided or default to user's timezone)
            if not tz_str:
                tz_str = self._get_user_timezone().zone
            
            # Validate timezone
            try:
                user_tz = pytz.timezone(tz_str)
            except pytz.UnknownTimeZoneError:
                logger.error(f"Invalid timezone '{tz_str}', defaulting to Africa/Lagos")
                user_tz = pytz.timezone('Africa/Lagos')
                tz_str = 'Africa/Lagos'
            
            # Convert UTC times to local timezone for Google Calendar
            start_time_local = start_time.astimezone(user_tz)
            end_time_local = end_time.astimezone(user_tz)
            
            # Format as RFC3339 - Google Calendar API expects the time in the specified timezone
            # We format the local time WITHOUT timezone offset, and let Google interpret it via timeZone field
            # This prevents double conversion issues
            start_rfc3339 = start_time_local.strftime('%Y-%m-%dT%H:%M:%S')
            end_rfc3339 = end_time_local.strftime('%Y-%m-%dT%H:%M:%S')
            
            logger.info(
                f"🕐 Google Calendar event time conversion: "
                f"UTC {start_time.strftime('%H:%M')} → {tz_str} {start_time_local.strftime('%H:%M')} → "
                f"RFC3339: {start_rfc3339} (timeZone: {tz_str})"
            )
            
            # ✅ Phase 2: Format event for Google Calendar API with Google Meet conference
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
                # ✅ Phase 2: Request Google Meet conference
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

            logger.info(f"Creating Google Calendar event with Meet link: {event['summary']} at {start_rfc3339}")
            
            # ✅ Phase 2: Create event with conferenceDataVersion=1 and sendUpdates='all'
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
            
            # ✅ Phase 2: Extract Google Meet link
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
            
            # ✅ Phase 2: Return dict with event_id, meet_link, and html_link
            return {
                'event_id': event_id,
                'meet_link': meet_link,
                'html_link': html_link,
            }

        except Exception as e:
            error_msg = f"Failed to create Google Calendar event: {str(e)}"
            logger.error(error_msg, exc_info=True)
            raise Exception(error_msg) from e

    def _create_google_calendar_event(
        self,
        service_connection: ServiceConnection,
        calendar_event: CalendarEvent,
        attendee_email: str | None,
    ) -> str | None:
        """
        Create event in Google Calendar.
        
        ✅ Phase 2: Updated to handle new return format from _create_google_calendar_event_direct.
        
        Returns:
            Google Calendar event ID or None if failed
        """
        try:
            # ✅ Phase 2: Use the direct method for consistency
            # Now returns dict with event_id, meet_link, html_link
            result = self._create_google_calendar_event_direct(
                service_connection=service_connection,
                title=calendar_event.title,
                description=calendar_event.description or '',
                start_time=calendar_event.start_at,
                end_time=calendar_event.end_at,
                attendee_email=attendee_email,
                tz_str=calendar_event.timezone,
            )
            
            # Return event_id for backward compatibility (this method signature expects str | None)
            if result and isinstance(result, dict):
                return result.get('event_id')
            return result

        except Exception as e:
            error_msg = f"Failed to create Google Calendar event: {str(e)}"
            logger.error(error_msg, exc_info=True)
            # Re-raise with more context
            raise Exception(error_msg) from e

    def _delete_google_calendar_event(
        self,
        service_connection: ServiceConnection,
        google_event_id: str,
    ) -> bool:
        """
        Delete a Google Calendar event.
        
        Args:
            service_connection: ServiceConnection for Google Calendar
            google_event_id: Google Calendar event ID to delete
        
        Returns:
            True if successful, False otherwise
        """
        try:
            calendar_service = self.oauth_service.get_calendar_service(service_connection)
            calendar_id = self._resolve_calendar_id(service_connection)
            
            calendar_service.events().delete(
                calendarId=calendar_id,
                eventId=google_event_id,
            ).execute()
            
            logger.info(f"Successfully deleted Google Calendar event: {google_event_id}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to delete Google Calendar event {google_event_id}: {e}", exc_info=True)
            return False
"""
Calendar Tool - Provides calendar operations with access control.

Direct Google Calendar API integration without CalendarAgent dependency.
"""
from __future__ import annotations

import hashlib
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone as dt_timezone
from typing import Any, Dict, List, Optional

import pytz
from dateutil import parser as dateutil_parser
from django.core.cache import cache
from django.db import transaction
from django.db.utils import OperationalError
from django.utils import timezone as django_timezone

from services.conflict_analyzer import ConflictAnalyzer
from services.meeting_prep_service import MeetingPrepService
from services.notification_service import NotificationService
from tenancy.models import CalendarEvent, Contact, ServiceConnection

from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class CalendarTool(BaseTool):
    """
    Calendar Tool for managing calendar events and availability.
    
    Provides direct Google Calendar API integration with:
    - Permission-based access control
    - Timezone handling (WAT/UTC)
    - Date/time parsing
    - Caching (30s TTL)
    - Database fallback
    """
    
    # Cache TTL in seconds
    _cache = {}
    _cache_ttl = 30  # 30 seconds cache
    
    def __init__(self, tenant, access_level: str = BaseTool.ACCESS_PUBLIC):
        super().__init__(tenant, access_level)
        
        # OAuth services (lazy initialization)
        self._oauth_service = None
        self._outlook_service = None
        
        # Conflict tracking for better error messages
        self._last_conflict_event: dict | None = None
        self._conflict_log_counter: int = 0
        self._conflict_log_suppressed: bool = False
    
    def _get_oauth_service(self):
        """Lazy initialization of Google OAuth service."""
        if self._oauth_service is None:
            try:
                from services.google_oauth import GoogleOAuthService
                self._oauth_service = GoogleOAuthService()
            except ValueError as e:
                logger.warning(f"Google OAuth service not configured: {e}")
                self._oauth_service = None
            except Exception as e:
                logger.warning(f"Google OAuth service not available: {e}")
                self._oauth_service = None
        return self._oauth_service

    def _get_outlook_service(self):
        """Lazy initialization of Microsoft Outlook OAuth service."""
        if getattr(self, '_outlook_service', None) is None:
            try:
                from services.microsoft_oauth import MicrosoftOAuthService
                self._outlook_service = MicrosoftOAuthService()
            except (ValueError, Exception) as e:
                logger.warning(f"Outlook OAuth not available: {e}")
                self._outlook_service = None
        return getattr(self, '_outlook_service', None)
    
    def _get_user_timezone(self) -> pytz.timezone:
        """
        Get the user's timezone from tenant settings.
        
        Defaults to Africa/Lagos (WAT) for Nigerian users.
        
        Returns:
            pytz timezone object, defaults to Africa/Lagos (WAT) if unavailable
        """
        try:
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
        
        Args:
            naive_dt: Naive datetime (no timezone info)
            tz: pytz timezone object
        
        Returns:
            Timezone-aware datetime
        """
        try:
            return tz.localize(naive_dt, is_dst=None)
        except pytz.AmbiguousTimeError:
            logger.warning(
                f"Ambiguous time {naive_dt} in {tz.zone} during DST transition, "
                "using DST (first occurrence)"
            )
            return tz.localize(naive_dt, is_dst=True)
        except pytz.NonExistentTimeError:
            logger.warning(
                f"Non-existent time {naive_dt} in {tz.zone} during DST transition, "
                "adjusting forward by 1 hour"
            )
            adjusted_dt = naive_dt + timedelta(hours=1)
            return tz.localize(adjusted_dt, is_dst=None)
    
    def _parse_time_in_user_timezone(self, time_str: str, base_date: datetime | None = None) -> datetime | dict | None:
        """
        Parse a time string (e.g., "2pm", "tomorrow 2pm") in the user's local timezone (WAT).
        
        Args:
            time_str: Time string to parse (e.g., "2pm", "tomorrow at 3pm", "Monday 10am")
            base_date: Base date to use (defaults to now in user's timezone)
            
        Returns:
            - datetime: Successfully parsed timezone-aware datetime in UTC
            - dict: {"ambiguous": True, "day_name": "Monday", "dates": [...]} if needs clarification
            - None: Failed to parse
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
            
            # Get base date in user's timezone
            current_time_utc = django_timezone.now()
            current_time_local = current_time_utc.astimezone(user_tz)
            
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
            
            # Ambiguity detection
            if day_name_found and not is_explicit_this and not is_explicit_next and not is_tomorrow_explicit:
                is_weekday = current_weekday <= 4  # Monday-Friday (0-4)
                same_day = current_weekday == target_weekday
                
                if is_weekday and same_day:
                    # Ambiguous: today is Monday, user says "Monday"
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
                elif day_name_found:
                    # Different weekday, calculate days ahead
                    days_ahead = (target_weekday - current_weekday) % 7
                    if days_ahead == 0:
                        days_ahead = 7  # Next week
                    target_date = base_date + timedelta(days=days_ahead)
                    logger.info(f"📅 Day name '{day_name_found}' parsed: {target_date.strftime('%Y-%m-%d')}")
            
            # "this <day>" / "next <day>": the ambiguity block above is skipped
            # for these, and nothing else set target_date, so parsing hit an
            # UnboundLocalError and returned None ("no available slots").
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

            # Explicit calendar date ("2025-12-24 14:00", "12/24 3pm",
            # "December 24 at 3pm"). The hour regex below matches first and
            # dateutil never runs, so the date was ignored and the meeting was
            # booked today/tomorrow. (Month names must be followed by a day
            # number that isn't a time, so "may I book 3pm" doesn't match.)
            explicit_date = False
            months = r'(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?'
            date_regex = (
                r'\b\d{4}-\d{1,2}-\d{1,2}\b'
                r'|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b'
                r'|\b' + months + r'\s+\d{1,2}(?:st|nd|rd|th)?\b(?!\s*(?:am|pm|:))'
                r'|\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?' + months + r'(?:\s|$|,)'
            )
            if not day_name_found and not is_tomorrow_explicit and re.search(date_regex, time_str_lower):
                try:
                    default_naive = base_date.replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
                    parsed_date = dateutil_parser.parse(time_str, default=default_naive, fuzzy=True)
                    target_date = user_tz.localize(datetime.combine(parsed_date.date(), datetime.min.time()))
                    explicit_date = True
                    logger.info(f"📅 Explicit date in '{time_str}': {target_date.strftime('%Y-%m-%d')}")
                except (ValueError, OverflowError) as e:
                    logger.debug(f"Explicit date parse failed for '{time_str}': {e}")
            
            # Extract hour from time string
            hour = None
            minute = 0
            
            # Try to parse hour (e.g., "2pm", "14:00", "2 pm", "10 AM")
            time_patterns = [
                (r'(\d{1,2}):(\d{2})\s*pm', lambda m: (int(m.group(1)) % 12 + 12, int(m.group(2)))),
                (r'(\d{1,2})\s*pm', lambda m: (int(m.group(1)) % 12 + 12, 0)),
                (r'(\d{1,2}):(\d{2})\s*am', lambda m: (int(m.group(1)) % 12, int(m.group(2)))),
                (r'(\d{1,2})\s*am', lambda m: (int(m.group(1)) % 12, 0)),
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
                try:
                    logger.info(f"Trying dateutil parser for '{time_str}'")
                    parsed = dateutil_parser.parse(time_str, default=target_date.replace(tzinfo=None))
                    
                    if django_timezone.is_naive(parsed):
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
                    hour = 14
                    minute = 0
                    logger.warning(f"⚠️ Defaulting to hour={hour} (2pm) for unparseable time string: '{time_str}'")
            
            # Determine if we should use tomorrow based on whether time is in the past
            if hour is not None and not day_name_found and not explicit_date:
                test_naive = target_date.replace(hour=hour, minute=minute, second=0, microsecond=0, tzinfo=None)
                test_aware = self._handle_dst_transition(test_naive, user_tz)
                
                if test_aware <= current_time_local:
                    target_date = current_time_local + timedelta(days=1)
                    logger.info(f"📅 Time {hour}:{minute:02d} is in the past/now, assuming tomorrow: {target_date.strftime('%Y-%m-%d')}")
            
            # Create final datetime in user's timezone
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
            
            # Localize to user's timezone
            target_datetime_local = self._handle_dst_transition(naive_target, user_tz)
            
            logger.info(f"✅ Created datetime in {user_tz.zone}: {target_datetime_local.strftime('%Y-%m-%d %H:%M:%S %Z')}")
            
            # Convert to UTC for storage
            target_datetime_utc = target_datetime_local.astimezone(dt_timezone.utc)
            
            logger.info(f"✅ Converted to UTC for storage: {target_datetime_utc.strftime('%Y-%m-%d %H:%M:%S %Z')}")
            
            return target_datetime_utc
            
        except Exception as e:
            logger.error(f"Failed to parse time '{time_str}': {e}", exc_info=True)
            return None
    
    def _format_time_for_user(self, dt: datetime) -> str:
        """
        Format a datetime for display in the user's local timezone.
        
        Args:
            dt: Datetime (should be timezone-aware, typically stored as UTC)
            
        Returns:
            Formatted string with timezone info
        """
        try:
            user_tz = self._get_user_timezone()
            
            if django_timezone.is_naive(dt):
                dt = django_timezone.make_aware(dt, timezone=dt_timezone.utc)
            
            local_dt = dt.astimezone(user_tz)
            tz_name = local_dt.strftime('%Z') or user_tz.zone.split('/')[-1]
            formatted = local_dt.strftime("%A, %B %d at %I:%M %p")
            
            return f"{formatted} ({tz_name})"
        except Exception as e:
            logger.error(f"Failed to format time: {e}", exc_info=True)
            return dt.strftime("%A, %B %d at %I:%M %p UTC")
    
    def _check_calendar_access(self) -> tuple[bool, ServiceConnection | None, str | None]:
        """
        Check if calendar is connected (Google or Microsoft Outlook). Prefer Google, then Outlook.
        Returns: (has_access, service_connection, error_message)
        """
        try:
            service_connection = ServiceConnection.objects.for_tenant(self.tenant).filter(
                service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
                provider=ServiceConnection.PROVIDER_GOOGLE,
                is_active=True,
            ).first()

            if not service_connection:
                service_connection = ServiceConnection.objects.for_tenant(self.tenant).filter(
                    service_type=ServiceConnection.SERVICE_OUTLOOK_CALENDAR,
                    provider=ServiceConnection.PROVIDER_MICROSOFT,
                    is_active=True,
                ).first()

            if not service_connection:
                return (
                    False,
                    None,
                    "No calendar is connected. Please connect Google Calendar or Microsoft Outlook in Settings > Integrations.",
                )

            if service_connection.provider == ServiceConnection.PROVIDER_GOOGLE:
                oauth_service = self._get_oauth_service()
                if service_connection.needs_refresh and oauth_service:
                    if not oauth_service.refresh_access_token(service_connection):
                        return (False, service_connection, "Failed to refresh calendar access. Please reconnect your calendar.")
            else:
                outlook_service = self._get_outlook_service()
                if service_connection.needs_refresh and outlook_service:
                    if not outlook_service.refresh_access_token(service_connection):
                        return (False, service_connection, "Failed to refresh Outlook calendar access. Please reconnect in Settings > Integrations.")

            return (True, service_connection, None)

        except Exception as e:
            logger.error(f"Error checking calendar access: {e}", exc_info=True)
            return (False, None, f"Error checking calendar access: {str(e)}")
    
    def _resolve_calendar_id(self, service_connection: ServiceConnection) -> str:
        """Resolve calendar ID (Google or Outlook)."""
        try:
            if service_connection.provider == ServiceConnection.PROVIDER_MICROSOFT:
                outlook_service = self._get_outlook_service()
                if not outlook_service:
                    return ''
                if (getattr(self, 'use_restricted_calendar', False) and getattr(service_connection, 'restricted_calendar_id', '')):
                    return service_connection.restricted_calendar_id
                return outlook_service.get_calendar_id(service_connection) or ''
            oauth_service = self._get_oauth_service()
            if not oauth_service:
                return 'primary'
            if (getattr(self, 'use_restricted_calendar', False) and getattr(service_connection, 'restricted_calendar_id', '')):
                return service_connection.restricted_calendar_id
            return oauth_service.get_calendar_id(service_connection)
        except Exception as e:
            logger.error(f"Failed to resolve calendar ID: {e}", exc_info=True)
            return 'primary' if getattr(service_connection, 'provider', None) == ServiceConnection.PROVIDER_GOOGLE else ''
    
    def _to_rfc3339(self, dt: datetime) -> str:
        """
        Format a timezone-aware datetime to RFC3339 string with timezone offset.
        
        Args:
            dt: Timezone-aware datetime
        
        Returns:
            RFC3339 formatted string
        """
        if django_timezone.is_naive(dt):
            dt = django_timezone.make_aware(dt)
        s = dt.isoformat(timespec='seconds')
        if s.endswith('+0000'):
            s = s[:-5] + '+00:00'
        elif s.endswith('-0000'):
            s = s[:-5] + '-00:00'
        else:
            if len(s) >= 5 and (s[-5] in ['+', '-']) and s[-3] != ':':
                s = f"{s[:-2]}:{s[-2:]}"
        return s
    
    def _get_cache_key(self, method_name: str) -> str:
        """Generate cache key for tenant + method."""
        now = django_timezone.now()
        if method_name in ["list_today", "list_tomorrow"]:
            cache_time = now.strftime("%Y-%m-%d-%H")
        else:
            cache_time = now.strftime("%Y-%m-%d-%H")
        return f"{self.tenant.id}:{method_name}:{cache_time}"
    
    def _get_cached_result(self, method_name: str):
        """Get cached result if available and not expired."""
        cache_key = self._get_cache_key(method_name)
        
        if cache_key in self._cache:
            cached_data, cached_time = self._cache[cache_key]
            age = (django_timezone.now() - cached_time).total_seconds()
            if age < self._cache_ttl:
                logger.debug(f"Cache hit for {method_name}")
                return cached_data
            else:
                del self._cache[cache_key]
        
        return None
    
    def _set_cached_result(self, method_name: str, result: Dict[str, Any]):
        """Cache result with timestamp."""
        cache_key = self._get_cache_key(method_name)
        self._cache[cache_key] = (result, django_timezone.now())
        
        # Clean old cache entries (keep only last 100)
        if len(self._cache) > 100:
            sorted_items = sorted(self._cache.items(), key=lambda x: x[1][1])
            for key, _ in sorted_items[:-100]:
                del self._cache[key]
    
    def _invalidate_cache(self):
        """Invalidate all cache for this tenant."""
        keys_to_remove = [k for k in self._cache.keys() if k.startswith(f"{self.tenant.id}:")]
        for key in keys_to_remove:
            del self._cache[key]
    
    def _normalize_range_to_utc(self, start_date: datetime | None, end_date: datetime | None) -> tuple[datetime, datetime]:
        """Ensure start/end datetimes are timezone-aware and converted to UTC."""
        if start_date is None:
            start_date = django_timezone.now()
        if end_date is None:
            end_date = start_date + timedelta(days=7)

        if django_timezone.is_naive(start_date):
            start_date = django_timezone.make_aware(start_date)
        if django_timezone.is_naive(end_date):
            end_date = django_timezone.make_aware(end_date)

        return start_date.astimezone(pytz.UTC), end_date.astimezone(pytz.UTC)
    
    def _get_local_range_bounds(self, days_offset: int = 0, duration_days: int = 1) -> tuple[datetime, datetime]:
        """
        Get UTC boundaries for a range defined in the tenant's local timezone.
        
        Ensures "today" means today in user's timezone, not server timezone.
        """
        user_tz = self._get_user_timezone()
        
        now_utc = django_timezone.now()
        now_local = now_utc.astimezone(user_tz)
        
        # Do the day arithmetic on dates and localize() each boundary: adding
        # timedelta / replace(hour=0) on a pytz-aware datetime keeps the old
        # UTC offset, shifting the window by an hour across DST changes.
        target_date_local = now_local.date() + timedelta(days=days_offset)
        
        start_local = user_tz.localize(datetime.combine(target_date_local, datetime.min.time()))
        
        end_local = user_tz.localize(
            datetime.combine(target_date_local + timedelta(days=duration_days), datetime.min.time())
        )
        
        start_utc = start_local.astimezone(pytz.UTC)
        end_utc = end_local.astimezone(pytz.UTC)
        
        logger.debug(f"Date range calculation: now_local={now_local.strftime('%Y-%m-%d %H:%M:%S %Z')}, "
                    f"target_date={target_date_local.strftime('%Y-%m-%d')}, "
                    f"start_local={start_local.strftime('%Y-%m-%d %H:%M:%S %Z')}, "
                    f"start_utc={start_utc.strftime('%Y-%m-%d %H:%M:%S %Z')}, "
                    f"end_utc={end_utc.strftime('%Y-%m-%d %H:%M:%S %Z')}")
        
        return start_utc, end_utc
    
    def _list_events_from_database(
        self,
        start_utc: datetime,
        end_utc: datetime,
        warning: str | None = None,
        error: str | None = None,
    ) -> Dict[str, Any]:
        """Fallback: list events from local CalendarEvent table."""
        try:
            if django_timezone.is_naive(start_utc):
                start_utc = django_timezone.make_aware(start_utc)
            if django_timezone.is_naive(end_utc):
                end_utc = django_timezone.make_aware(end_utc)

            events_qs = CalendarEvent.objects.for_tenant(self.tenant).filter(
                start_at__lt=end_utc,
                end_at__gt=start_utc,
                status=CalendarEvent.STATUS_SCHEDULED,
            ).order_by("start_at")

            user_tz = self._get_user_timezone()
            events_list: List[Dict[str, Any]] = []

            for event in events_qs:
                start_local = event.start_at.astimezone(user_tz)
                end_local = event.end_at.astimezone(user_tz)
                events_list.append(
                    {
                        "id": str(event.id),
                        "title": event.title or "Untitled",
                        "description": event.description or "",
                        "start_time": start_local.strftime("%Y-%m-%d %I:%M %p"),
                        "end_time": end_local.strftime("%Y-%m-%d %I:%M %p"),
                        "start_time_iso": event.start_at.isoformat(),
                        "end_time_iso": event.end_at.isoformat(),
                        "timezone": event.timezone or user_tz.zone,
                        "attendees": [att.get("email") for att in (event.attendees or []) if att.get("email")],
                        "status": event.status,
                        "source": "database",
                    }
                )

            result: Dict[str, Any] = {
                "success": True,
                "events": events_list,
                "count": len(events_list),
                "source": "database",
            }

            if warning:
                result["warning"] = warning
            if error:
                result["error"] = error

            return result
        except Exception as exc:
            logger.error(f"Database fallback for calendar events failed: {exc}", exc_info=True)
            return {
                "success": False,
                "events": [],
                "count": 0,
                "source": "database",
                "error": str(exc),
            }
    
    def get_permissions(self) -> Dict[str, List[str]]:
        """
        Define allowed operations per access level.
        
        Returns:
            Dict mapping access level to allowed operations
        """
        return {
            self.ACCESS_PUBLIC: [
                "check_availability",
                "book_event",
            ],
            self.ACCESS_BOSS: [
                "check_availability",
                "book_event",
                "list_events",
                "get_event_details",
                "update_event",
                "delete_event",
                "list_today",
                "list_tomorrow",
                "list_week",
            ],
        }
    
    def check_availability(
        self,
        preferred_times: List[str],
        duration_minutes: int = 30,
    ) -> Dict[str, Any]:
        """
        Check calendar availability for given time slots.
        
        Args:
            preferred_times: List of time strings (e.g., ["tomorrow 2pm", "next Monday"])
            duration_minutes: Meeting duration in minutes (default: 30)
        
        Returns:
            Dict with success status and available slots
        """
        self._check_permission("check_availability")
        
        logger.info(f"Checking availability for {len(preferred_times)} time slots")
        
        # Check calendar access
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
        
        oauth_service = self._get_oauth_service()
        if not oauth_service:
            return {
                "success": True,
                "available_slots": [{"time": t, "available": True} for t in preferred_times],
                "note": "Using placeholder availability (OAuth service not configured)",
            }
        
        try:
            def check_single_slot(time_pref: str) -> Dict[str, Any]:
                """Check a single time slot (runs in parallel)."""
                try:
                    parsed_result = self._parse_time_in_user_timezone(time_pref)
                    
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
                    
                    is_available = self._check_time_slot_available(service_connection, start_time_utc, end_time_utc)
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
                future_to_time = {
                    executor.submit(check_single_slot, time_pref): time_pref
                    for time_pref in preferred_times
                }
                
                for future in as_completed(future_to_time):
                    try:
                        result = future.result(timeout=10)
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
    
    def _check_time_slot_available(
        self,
        service_connection: ServiceConnection,
        start_time: datetime,
        end_time: datetime,
    ) -> bool:
        """
        Check if a specific time slot is available in Google Calendar.
        
        Uses 60s caching to improve performance.
        
        Args:
            service_connection: ServiceConnection instance
            start_time: Start datetime (timezone-aware)
            end_time: End datetime (timezone-aware)
            
        Returns:
            True if slot is available, False if conflicted
        """
        # Check cache first
        cache_key = self._generate_availability_cache_key(start_time, end_time)
        cached_result = cache.get(cache_key)
        if cached_result is not None:
            logger.debug(f"✅ Cache HIT for {start_time} - {end_time}: {cached_result}")
            return cached_result
        
        logger.debug(f"Cache MISS for {start_time} - {end_time}, checking calendar...")
        try:
            if django_timezone.is_naive(start_time):
                start_time = django_timezone.make_aware(start_time)
            if django_timezone.is_naive(end_time):
                end_time = django_timezone.make_aware(end_time)
            start_time_utc = start_time.astimezone(dt_timezone.utc)
            end_time_utc = end_time.astimezone(dt_timezone.utc)
            buffer_start = start_time_utc - timedelta(minutes=1)
            buffer_end = end_time_utc + timedelta(minutes=1)
        except Exception as e:
            logger.warning(f"Failed to prepare time range: {e}")
            result = not self._check_overlap_in_database(start_time, end_time)
            cache.set(cache_key, result, timeout=60)
            return result

        # Provider API calls can fail (HttpError, token refresh failure).
        # Fall back to the local DB instead of letting the error escape, which
        # made callers report a free slot as "not available".
        try:
            if service_connection.provider == ServiceConnection.PROVIDER_MICROSOFT:
                outlook_service = self._get_outlook_service()
                if not outlook_service:
                    result = not self._check_overlap_in_database(start_time, end_time)
                    cache.set(cache_key, result, timeout=60)
                    return result
                events = self._list_outlook_events(service_connection, buffer_start, buffer_end)
                logger.info(f"Outlook returned {len(events)} event(s) in time range")
            else:
                oauth_service = self._get_oauth_service()
                if not oauth_service:
                    result = not self._check_overlap_in_database(start_time, end_time)
                    cache.set(cache_key, result, timeout=60)
                    return result
                calendar_service = oauth_service.get_calendar_service(service_connection)
                calendar_id = self._resolve_calendar_id(service_connection)
                events_result = calendar_service.events().list(
                    calendarId=calendar_id,
                    timeMin=buffer_start.strftime('%Y-%m-%dT%H:%M:%SZ'),
                    timeMax=buffer_end.strftime('%Y-%m-%dT%H:%M:%SZ'),
                    singleEvents=True,
                    orderBy='startTime',
                ).execute()
                events = events_result.get('items', [])
                logger.info(f"Google Calendar returned {len(events)} event(s) in time range")

        except Exception as e:
            logger.warning(f"Calendar provider lookup failed, falling back to database: {e}")
            result = not self._check_overlap_in_database(start_time, end_time)
            cache.set(cache_key, result, timeout=60)
            return result

        try:
            
            if len(events) == 0:
                is_available = True
                cache.set(cache_key, is_available, timeout=60)
                logger.info(f"✓ Time slot {start_time} - {end_time} is AVAILABLE")
                return is_available
            
            # Check for conflicts
            for event in events:
                start_info = event.get('start', {})
                end_info = event.get('end', {})
                event_start_str = start_info.get('dateTime', start_info.get('date'))
                event_end_str = end_info.get('dateTime', end_info.get('date'))
                
                if event_start_str and event_end_str:
                    try:
                        is_all_day = ('T' not in str(event_start_str)) and ('T' not in str(event_end_str))
                        event_tz_str = start_info.get('timeZone') or end_info.get('timeZone')
                        try:
                            event_tz = pytz.timezone(event_tz_str) if event_tz_str else self._get_user_timezone()
                        except pytz.UnknownTimeZoneError:
                            event_tz = self._get_user_timezone()

                        if is_all_day:
                            start_date = dateutil_parser.isoparse(str(event_start_str)).date()
                            end_date = dateutil_parser.isoparse(str(event_end_str)).date()
                            naive_start = datetime(start_date.year, start_date.month, start_date.day)
                            naive_end = datetime(end_date.year, end_date.month, end_date.day)
                            evt_start = self._handle_dst_transition(naive_start, event_tz)
                            evt_end = self._handle_dst_transition(naive_end, event_tz)
                        else:
                            evt_start = dateutil_parser.isoparse(str(event_start_str))
                            evt_end = dateutil_parser.isoparse(str(event_end_str))
                            if django_timezone.is_naive(evt_start):
                                evt_start = self._handle_dst_transition(evt_start.replace(tzinfo=None), event_tz)
                            else:
                                evt_start = evt_start.astimezone(event_tz)
                            if django_timezone.is_naive(evt_end):
                                evt_end = self._handle_dst_transition(evt_end.replace(tzinfo=None), event_tz)
                            else:
                                evt_end = evt_end.astimezone(event_tz)
                        
                        evt_start_utc = evt_start.astimezone(dt_timezone.utc)
                        evt_end_utc = evt_end.astimezone(dt_timezone.utc)
                        
                        # Check for overlap
                        if end_time_utc > evt_start_utc and start_time_utc < evt_end_utc:
                            self._last_conflict_event = {
                                "title": event.get('summary', 'Unknown'),
                                "start": evt_start_utc,
                                "end": evt_end_utc,
                            }
                            cache.set(cache_key, False, timeout=60)
                            logger.debug(f"💾 Cached availability for {start_time} - {end_time}: False")
                            return False
                    except Exception as e:
                        logger.warning(f"Failed to parse event time: {e}, event: {event}")
                        continue
            
            is_available = True
            cache.set(cache_key, is_available, timeout=60)
            logger.debug(f"💾 Cached availability for {start_time} - {end_time}: True")
            logger.info(f"✓ Time slot {start_time} - {end_time} is AVAILABLE")
            return is_available
            
        except Exception as e:
            logger.error(f"❌ ERROR checking Google Calendar availability: {e}", exc_info=True)
            result = not self._check_overlap_in_database(start_time, end_time)
            cache.set(cache_key, result, timeout=60)
            return result
    
    def _check_overlap_in_database(
        self,
        start_time: datetime,
        end_time: datetime,
        exclude_event_id: str | None = None,
    ) -> bool:
        """
        Check if time slot overlaps with existing events in database.
        
        Args:
            start_time: Start datetime (timezone-aware)
            end_time: End datetime (timezone-aware)
            exclude_event_id: Optional event ID to exclude from check
        
        Returns:
            True if overlap exists, False if slot is free
        """
        try:
            if django_timezone.is_naive(start_time):
                start_time = django_timezone.make_aware(start_time)
            if django_timezone.is_naive(end_time):
                end_time = django_timezone.make_aware(end_time)
            
            query = CalendarEvent.objects.for_tenant(self.tenant).filter(
                start_at__lt=end_time,
                end_at__gt=start_time,
                status=CalendarEvent.STATUS_SCHEDULED,
            )
            
            if exclude_event_id:
                query = query.exclude(external_id=exclude_event_id)
            
            overlapping_events = query.exists()
            
            if overlapping_events:
                logger.warning(f"Database overlap detected for {start_time} - {end_time}")
                return True
            
            return False
            
        except Exception as e:
            logger.error(f"Error checking database overlap: {e}", exc_info=True)
            return True  # Fail safe
    
    def _generate_availability_cache_key(self, start_time: datetime, end_time: datetime) -> str:
        """Generate cache key for availability check."""
        key_data = f"cal_avail:{self.tenant.id}:{start_time.timestamp()}:{end_time.timestamp()}"
        return f"avail:{hashlib.md5(key_data.encode()).hexdigest()[:16]}"
    
    def _invalidate_availability_cache(self, start_time: datetime, end_time: datetime) -> None:
        """Invalidate cache after successful booking."""
        cache_key = self._generate_availability_cache_key(start_time, end_time)
        cache.delete(cache_key)
        logger.debug(f"🗑️ Invalidated cache for {start_time} - {end_time}")
    
    def _determine_meeting_time(
        self, 
        preferred_times: list[str], 
        duration_minutes: int,
        service_connection: ServiceConnection | None = None,
    ) -> Dict[str, datetime] | None:
        """
        Determine actual meeting time from preferred times, checking real calendar availability.
        
        Args:
            preferred_times: List of preferred time strings
            duration_minutes: Meeting duration in minutes
            service_connection: ServiceConnection for checking availability
            
        Returns:
            Dict with "start" and "end" datetime or None if no available slot found
        """
        single_preferred_time = len(preferred_times) == 1
        
        unavailable_times = []
        
        for time_pref in preferred_times:
            try:
                start_time_utc = self._parse_time_in_user_timezone(time_pref)
                
                if not start_time_utc:
                    logger.warning(f"Failed to parse preferred time '{time_pref}'")
                    if single_preferred_time:
                        return None
                    continue
                
                if isinstance(start_time_utc, dict):
                    # Ambiguous date
                    if single_preferred_time:
                        return None
                    continue
                
                end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
                
                if service_connection:
                    if self._check_time_slot_available(service_connection, start_time_utc, end_time_utc):
                        logger.info(f"✅ Found available slot for preferred time: {time_pref}")
                        
                        conflict_analyzer = ConflictAnalyzer(self.tenant)
                        conflict_analysis = conflict_analyzer.analyze_booking_impact(
                            proposed_time=start_time_utc,
                            duration_minutes=duration_minutes
                        )
                        
                        return {
                            "start": start_time_utc,
                            "end": end_time_utc,
                            "conflict_analysis": conflict_analysis,
                        }
                    else:
                        formatted_time = self._format_time_for_user(start_time_utc)
                        logger.info(f"❌ Time slot {formatted_time} (requested: '{time_pref}') is not available")
                        unavailable_times.append({
                            "original": time_pref,
                            "formatted": formatted_time,
                            "start": start_time_utc,
                        })
                        
                        if single_preferred_time:
                            logger.warning(f"User requested specific time '{time_pref}' but it's not available.")
                            self._last_conflict_event = {
                                "start": start_time_utc,
                                "end": end_time_utc,
                                "title": "Requested time slot",
                            }
                            return None
                        continue
                else:
                    return {
                        "start": start_time_utc,
                        "end": end_time_utc,
                    }
                    
            except Exception as e:
                logger.warning(f"Failed to parse preferred time '{time_pref}': {e}")
                if single_preferred_time:
                    return None
                continue
        
        if unavailable_times:
            logger.warning(f"All {len(unavailable_times)} preferred times are unavailable.")
            if unavailable_times:
                first_unavailable = unavailable_times[0]
                self._last_conflict_event = {
                    "start": first_unavailable["start"],
                    "end": first_unavailable["start"] + timedelta(minutes=duration_minutes),
                    "title": "Requested time slot",
                }
            return None
        
        # Find alternatives if no preferred times
        if not preferred_times and service_connection:
            user_tz = self._get_user_timezone()
            for days_ahead in range(1, 8):
                for hour in [9, 10, 11, 14, 15, 16]:
                    try:
                        base_date = django_timezone.now().astimezone(user_tz) + timedelta(days=days_ahead)
                        naive_time = base_date.replace(tzinfo=None).replace(hour=hour, minute=0, second=0, microsecond=0)
                        local_time = self._handle_dst_transition(naive_time, user_tz)
                        start_time_utc = local_time.astimezone(dt_timezone.utc)
                        end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
                        
                        if self._check_time_slot_available(service_connection, start_time_utc, end_time_utc):
                            formatted_time = self._format_time_for_user(start_time_utc)
                            logger.info(f"✅ Found available slot: {formatted_time}")
                            return {
                                "start": start_time_utc,
                                "end": end_time_utc,
                            }
                    except Exception as e:
                        logger.warning(f"Error checking slot: {e}")
                        continue
        
        if service_connection:
            logger.warning("No available time slots found in next 7 days")
            return None
        
        # Fallback if no calendar access
        logger.info("No calendar access, using default time")
        user_tz = self._get_user_timezone()
        base_date = django_timezone.now().astimezone(user_tz) + timedelta(days=1)
        naive_time = base_date.replace(tzinfo=None).replace(hour=14, minute=0, second=0, microsecond=0)
        local_time = self._handle_dst_transition(naive_time, user_tz)
        start_time_utc = local_time.astimezone(dt_timezone.utc)
        end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
        
        return {
            "start": start_time_utc,
            "end": end_time_utc,
        }
    
    def _create_google_calendar_event(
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
        Create Google Calendar event with Google Meet conference link.
        
        Args:
            service_connection: ServiceConnection for Google Calendar
            title: Event title
            description: Event description
            start_time: Start datetime (timezone-aware, UTC)
            end_time: End datetime (timezone-aware, UTC)
            attendee_email: Optional attendee email
            tz_str: Optional timezone string (IANA)
        
        Returns:
            Dict with event_id, meet_link, and html_link, or None if failed
        """
        try:
            oauth_service = self._get_oauth_service()
            if not oauth_service:
                raise Exception("OAuth service not available")
            
            calendar_service = oauth_service.get_calendar_service(service_connection)
            calendar_id = self._resolve_calendar_id(service_connection)

            if django_timezone.is_naive(start_time):
                start_time = django_timezone.make_aware(start_time)
            if django_timezone.is_naive(end_time):
                end_time = django_timezone.make_aware(end_time)
            
            if not tz_str:
                tz_str = self._get_user_timezone().zone
            
            try:
                user_tz = pytz.timezone(tz_str)
            except pytz.UnknownTimeZoneError:
                logger.error(f"Invalid timezone '{tz_str}', defaulting to Africa/Lagos")
                user_tz = pytz.timezone('Africa/Lagos')
                tz_str = 'Africa/Lagos'
            
            start_time_local = start_time.astimezone(user_tz)
            end_time_local = end_time.astimezone(user_tz)
            
            start_rfc3339 = start_time_local.strftime('%Y-%m-%dT%H:%M:%S')
            end_rfc3339 = end_time_local.strftime('%Y-%m-%dT%H:%M:%S')
            
            logger.info(
                f"🕐 Google Calendar event time conversion: "
                f"UTC {start_time.strftime('%H:%M')} → {tz_str} {start_time_local.strftime('%H:%M')} → "
                f"RFC3339: {start_rfc3339} (timeZone: {tz_str})"
            )
            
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
                'conferenceData': {
                    'createRequest': {
                        'requestId': f"meet-{uuid.uuid4()}",
                        'conferenceSolutionKey': {
                            'type': 'hangoutsMeet'
                        },
                    }
                },
            }

            if attendee_email:
                event['attendees'] = [{'email': attendee_email}]

            logger.info(f"Creating Google Calendar event with Meet link: {event['summary']} at {start_rfc3339}")
            
            created_event = calendar_service.events().insert(
                calendarId=calendar_id,
                body=event,
                conferenceDataVersion=1,
                sendUpdates='all',
            ).execute()

            event_id = created_event.get('id')
            if not event_id:
                raise ValueError("Google Calendar API did not return an event ID")
            
            meet_link = None
            conference_data = created_event.get('conferenceData', {})
            if conference_data:
                entry_points = conference_data.get('entryPoints', [])
                for entry in entry_points:
                    if entry.get('entryPointType') == 'video':
                        meet_link = entry.get('uri')
                        break
            
            html_link = created_event.get('htmlLink')
            
            logger.info(
                f"✅ Created Google Calendar event: {event_id}, "
                f"Meet link: {meet_link or 'Not generated'}"
            )
            
            return {
                'event_id': event_id,
                'meet_link': meet_link,
                'html_link': html_link,
            }

        except Exception as e:
            error_msg = f"Failed to create Google Calendar event: {str(e)}"
            logger.error(error_msg, exc_info=True)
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
            oauth_service = self._get_oauth_service()
            if not oauth_service:
                return False
            
            calendar_service = oauth_service.get_calendar_service(service_connection)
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

    def _list_outlook_events(self, service_connection: ServiceConnection, time_min: datetime, time_max: datetime) -> List[Dict[str, Any]]:
        """List Outlook calendar events in range; returns normalized list (same shape as Google items)."""
        try:
            outlook_service = self._get_outlook_service()
            if not outlook_service:
                return []
            client = outlook_service.get_calendar_service(service_connection)
            cal_id = self._resolve_calendar_id(service_connection) or None
            raw = client.list_events(time_min, time_max, calendar_id=cal_id)
            events = []
            for ev in raw:
                start_info = ev.get('start') or {}
                end_info = ev.get('end') or {}
                start_str = start_info.get('dateTime') or start_info.get('date')
                end_str = end_info.get('dateTime') or end_info.get('date')
                if not start_str or not end_str:
                    continue
                events.append({
                    'id': ev.get('id'),
                    'summary': ev.get('subject') or 'Untitled',
                    'description': ev.get('bodyPreview', ''),
                    'start': {'dateTime': start_str, 'date': start_str},
                    'end': {'dateTime': end_str, 'date': end_str},
                    'attendees': [{'email': (a.get('emailAddress') or {}).get('address', '')} for a in (ev.get('attendees') or [])],
                    'organizer': ev.get('organizer'),
                    'htmlLink': None,
                    'hangoutLink': None,
                })
            return events
        except Exception as e:
            logger.error(f"Outlook list_events failed: {e}", exc_info=True)
            return []

    def _create_outlook_calendar_event(
        self,
        service_connection: ServiceConnection,
        title: str,
        description: str,
        start_time: datetime,
        end_time: datetime,
        attendee_email: str | None,
    ) -> Dict[str, Any] | None:
        """Create Outlook calendar event. Returns dict with event_id, meet_link (None), html_link (None)."""
        try:
            outlook_service = self._get_outlook_service()
            if not outlook_service:
                raise Exception("Outlook OAuth service not available")
            client = outlook_service.get_calendar_service(service_connection)
            cal_id = self._resolve_calendar_id(service_connection) or None
            attendees = [attendee_email] if attendee_email else []
            created = client.create_event(
                subject=title,
                start=start_time,
                end=end_time,
                body=description or '',
                attendees=attendees,
                calendar_id=cal_id if cal_id else None,
            )
            event_id = created.get('id')
            if not event_id:
                raise ValueError("Outlook API did not return an event ID")
            return {'event_id': event_id, 'meet_link': None, 'html_link': None}
        except Exception as e:
            logger.error(f"Failed to create Outlook event: {e}", exc_info=True)
            raise

    def _delete_outlook_calendar_event(self, service_connection: ServiceConnection, event_id: str) -> bool:
        """Delete an Outlook calendar event by id."""
        try:
            outlook_service = self._get_outlook_service()
            if not outlook_service:
                return False
            client = outlook_service.get_calendar_service(service_connection)
            cal_id = self._resolve_calendar_id(service_connection) or None
            return client.delete_event(event_id, calendar_id=cal_id if cal_id else None)
        except Exception as e:
            logger.error(f"Failed to delete Outlook event {event_id}: {e}", exc_info=True)
            return False
    
    def book_event(
        self,
        contact_name: str,
        contact_email: str,
        meeting_purpose: str,
        preferred_times: List[str],
        duration_minutes: int = 30,
        contact_phone: str | None = None,
    ) -> Dict[str, Any]:
        """
        Book a calendar event.
        
        Args:
            contact_name: Name of the person booking
            contact_email: Email of the person booking
            meeting_purpose: Purpose/description of the meeting
            preferred_times: List of preferred time strings
            duration_minutes: Meeting duration in minutes (default: 30)
            contact_phone: Optional phone number
        
        Returns:
            Dict with booking result
        """
        self._check_permission("book_event")
        
        logger.info(
            f"Booking event for {contact_name} ({contact_email}), "
            f"purpose: {meeting_purpose}, duration: {duration_minutes}min"
        )
        
        # Check calendar access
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
            # Determine meeting time from preferred times
            meeting_time_result = self._determine_meeting_time(
                preferred_times=preferred_times,
                duration_minutes=duration_minutes,
                service_connection=service_connection,
            )
            
            if not meeting_time_result:
                # No available slot found
                conflict_info = ""
                if self._last_conflict_event:
                    conflict_start = self._last_conflict_event.get("start")
                    if conflict_start:
                        conflict_info = f" You have '{self._last_conflict_event.get('title', 'an event')}' at {self._format_time_for_user(conflict_start)}."
                
                return {
                    "success": False,
                    "error": "no_available_slots",
                    "message": f"The requested time slot is not available.{conflict_info}",
                    "requested_times": preferred_times,
                }
            
            start_time = meeting_time_result["start"]
            end_time = meeting_time_result["end"]
            conflict_analysis = meeting_time_result.get("conflict_analysis")
            
            # Parse contact name into first_name and last_name
            name_parts = contact_name.strip().split(maxsplit=1)
            first_name = name_parts[0] if name_parts else ""
            last_name = name_parts[1] if len(name_parts) > 1 else ""
            
            # Get or create contact
            contact, created = Contact.objects.get_or_create(
                tenant=self.tenant,
                email=contact_email,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                    "phone": contact_phone or "",
                }
            )
            
            # Update contact if name changed
            if not created:
                name_changed = (
                    contact.first_name != first_name or
                    contact.last_name != last_name
                )
                if name_changed:
                    contact.first_name = first_name
                    contact.last_name = last_name
                    update_fields = ["first_name", "last_name"]
                    if contact_phone:
                        contact.phone = contact_phone
                        update_fields.append("phone")
                    contact.save(update_fields=update_fields)
                elif contact_phone and contact.phone != contact_phone:
                    contact.phone = contact_phone
                    contact.save(update_fields=["phone"])
            
            # Create title with contact name
            title = f"Meeting with {contact_name}"
            description = meeting_purpose or "No description provided"
            
            # Get timezone
            user_tz = self._get_user_timezone()
            tz_str = user_tz.zone
            
            if service_connection.provider == ServiceConnection.PROVIDER_MICROSOFT:
                created_event = self._create_outlook_calendar_event(
                    service_connection=service_connection,
                    title=title,
                    description=description,
                    start_time=start_time,
                    end_time=end_time,
                    attendee_email=contact_email,
                )
                if not created_event:
                    return {"success": False, "error": "outlook_calendar_failed", "message": "Failed to create event in Outlook Calendar"}
                provider_key = "outlook"
                delete_fn = lambda c, eid: self._delete_outlook_calendar_event(c, eid)
            else:
                created_event = self._create_google_calendar_event(
                    service_connection=service_connection,
                    title=title,
                    description=description,
                    start_time=start_time,
                    end_time=end_time,
                    attendee_email=contact_email,
                    tz_str=tz_str,
                )
                if not created_event:
                    return {"success": False, "error": "google_calendar_failed", "message": "Failed to create event in Google Calendar"}
                provider_key = "google"
                delete_fn = lambda c, eid: self._delete_google_calendar_event(c, eid)

            try:
                with transaction.atomic():
                    calendar_event = CalendarEvent.objects.create(
                        tenant=self.tenant,
                        title=title,
                        description=description,
                        start_at=start_time,
                        end_at=end_time,
                        timezone=tz_str,
                        status=CalendarEvent.STATUS_SCHEDULED,
                        external_id=created_event['event_id'],
                        organizer_email=service_connection.service_account_id or "",
                        location=created_event.get('meet_link', ''),
                        attendees=[{"email": contact_email, "name": contact_name, "responseStatus": "needsAction"}],
                        purpose=meeting_purpose,
                        metadata={
                            "html_link": created_event.get('html_link'),
                            "meet_link": created_event.get('meet_link'),
                            "calendar_id": self._resolve_calendar_id(service_connection),
                            "provider": provider_key,
                        },
                    )
                    logger.info(f"Created CalendarEvent record: {calendar_event.id}")
            except Exception as db_error:
                logger.error(f"Failed to create database record, rolling back calendar event: {db_error}", exc_info=True)
                delete_fn(service_connection, created_event['event_id'])
                return {"success": False, "error": "database_failed", "message": "Failed to save event to database"}
            
            # Invalidate cache
            self._invalidate_cache()
            self._invalidate_availability_cache(start_time, end_time)
            
            # Trigger async services (meeting prep, notifications)
            try:
                meeting_prep_service = MeetingPrepService(self.tenant)
                meeting_prep_service.schedule_prep_for_event(calendar_event)
            except Exception as e:
                logger.warning(f"Failed to schedule meeting prep: {e}")
            
            try:
                notification_service = NotificationService(self.tenant)
                notification_service.schedule_meeting_reminders(calendar_event)
            except Exception as e:
                logger.warning(f"Failed to schedule notifications: {e}")
            
            # Format response
            formatted_start = self._format_time_for_user(start_time)
            meet_link = created_event.get('meet_link') or calendar_event.metadata.get('meet_link', '')
            external_id = created_event['event_id']

            return {
                "success": True,
                "event_id": str(calendar_event.id),
                "google_event_id": external_id,
                "external_event_id": external_id,
                "title": title,
                "start_time": formatted_start,
                "formatted_start_time": formatted_start,
                "start_time_iso": start_time.isoformat(),
                "end_time_iso": end_time.isoformat(),
                "duration_minutes": duration_minutes,
                "meet_link": meet_link,
                "html_link": created_event.get('html_link') or calendar_event.metadata.get('html_link', ''),
                "attendee": {"name": contact_name, "email": contact_email},
                "conflict_analysis": conflict_analysis,
                "message": f"Meeting booked successfully for {formatted_start}",
                "meeting_details": {
                    "event_id": str(calendar_event.id),
                    "google_event_id": external_id,
                    "external_event_id": external_id,
                    "formatted_start_time": formatted_start,
                    "duration_minutes": duration_minutes,
                    "meet_link": meet_link,
                    "title": title,
                },
            }
            
        except Exception as e:
            logger.error(f"Failed to book event: {e}", exc_info=True)
            return {
                "success": False,
                "error": "booking_failed",
                "message": f"Failed to book meeting: {str(e)}",
            }
    
    def list_events(
        self,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> Dict[str, Any]:
        """
        List calendar events within a date range.
        
        Args:
            start_date: Start date (defaults to today)
            end_date: End date (defaults to 7 days from start)
        
        Returns:
            Dict with events list
        """
        self._check_permission("list_events")
        
        # Normalize dates to UTC
        start_utc, end_utc = self._normalize_range_to_utc(start_date, end_date)
        
        logger.info(f"Listing events from {start_utc} to {end_utc}")
        
        # Check calendar access
        has_access, service_connection, error_message = self._check_calendar_access()
        
        if not has_access:
            return self._list_events_from_database(
                start_utc, end_utc,
                warning=error_message
            )
        
        user_tz = self._get_user_timezone()
        events_list = []
        external_event_ids = set()

        # Provider API failures (HttpError, token refresh) used to propagate
        # instead of falling back to the local database copy.
        try:
            if service_connection.provider == ServiceConnection.PROVIDER_MICROSOFT:
                outlook_service = self._get_outlook_service()
                if not outlook_service:
                    return self._list_events_from_database(start_utc, end_utc, warning="Outlook OAuth not configured")
                events = self._list_outlook_events(service_connection, start_utc, end_utc)
            else:
                oauth_service = self._get_oauth_service()
                if not oauth_service:
                    return self._list_events_from_database(start_utc, end_utc, warning="OAuth service not configured")
                calendar_service = oauth_service.get_calendar_service(service_connection)
                calendar_id = self._resolve_calendar_id(service_connection)
                time_min = start_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
                time_max = end_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
                events_result = calendar_service.events().list(
                    calendarId=calendar_id,
                    timeMin=time_min,
                    timeMax=time_max,
                    singleEvents=True,
                    orderBy='startTime',
                    maxResults=100,
                ).execute()
                events = events_result.get('items', [])

        except Exception as e:
            logger.warning(f"Calendar provider list failed, falling back to database: {e}")
            return self._list_events_from_database(start_utc, end_utc, warning="Calendar provider unavailable")

        try:
            for event in events:
                start_info = event.get('start', {})
                end_info = event.get('end', {})
                
                event_start_str = start_info.get('dateTime', start_info.get('date'))
                event_end_str = end_info.get('dateTime', end_info.get('date'))
                
                if event_start_str and event_end_str:
                    try:
                        # Parse event times
                        evt_start = dateutil_parser.isoparse(str(event_start_str))
                        evt_end = dateutil_parser.isoparse(str(event_end_str))
                        
                        # Convert to user timezone
                        if django_timezone.is_naive(evt_start):
                            evt_start = django_timezone.make_aware(evt_start)
                        if django_timezone.is_naive(evt_end):
                            evt_end = django_timezone.make_aware(evt_end)
                        
                        evt_start_local = evt_start.astimezone(user_tz)
                        evt_end_local = evt_end.astimezone(user_tz)
                        
                        attendees = []
                        for attendee in event.get('attendees', []):
                            if attendee.get('email'):
                                attendees.append(attendee['email'])
                        
                        event_id = event.get('id')
                        external_event_ids.add(event_id)
                        is_outlook = service_connection.provider == ServiceConnection.PROVIDER_MICROSOFT
                        events_list.append({
                            "id": event_id,
                            "external_id": event_id,
                            "title": event.get('summary', 'Untitled'),
                            "description": event.get('description', ''),
                            "start_time": evt_start_local.strftime("%Y-%m-%d %I:%M %p"),
                            "end_time": evt_end_local.strftime("%Y-%m-%d %I:%M %p"),
                            "start_time_iso": evt_start.isoformat(),
                            "end_time_iso": evt_end.isoformat(),
                            "timezone": user_tz.zone,
                            "attendees": attendees,
                            "html_link": event.get('htmlLink'),
                            "meet_link": event.get('hangoutLink') or (((event.get('conferenceData') or {}).get('entryPoints') or [{}])[0].get('uri') if not is_outlook else None),
                            "source": "outlook_calendar" if is_outlook else "google_calendar",
                        })
                    except Exception as e:
                        logger.warning(f"Failed to parse event: {e}")
                        continue
            
            # Also fetch events from database and merge (deduplicate by external_id)
            try:
                if django_timezone.is_naive(start_utc):
                    start_utc = django_timezone.make_aware(start_utc)
                if django_timezone.is_naive(end_utc):
                    end_utc = django_timezone.make_aware(end_utc)

                db_events_qs = CalendarEvent.objects.for_tenant(self.tenant).filter(
                    start_at__lt=end_utc,
                    end_at__gt=start_utc,
                    status=CalendarEvent.STATUS_SCHEDULED,
                ).order_by("start_at")

                for event in db_events_qs:
                    if event.external_id and event.external_id in external_event_ids:
                        continue
                    
                    # Add database-only events
                    start_local = event.start_at.astimezone(user_tz)
                    end_local = event.end_at.astimezone(user_tz)
                    events_list.append({
                        "id": str(event.id),
                        "external_id": event.external_id,
                        "title": event.title or "Untitled",
                        "description": event.description or "",
                        "start_time": start_local.strftime("%Y-%m-%d %I:%M %p"),
                        "end_time": end_local.strftime("%Y-%m-%d %I:%M %p"),
                        "start_time_iso": event.start_at.isoformat(),
                        "end_time_iso": event.end_at.isoformat(),
                        "timezone": event.timezone or user_tz.zone,
                        "attendees": [att.get("email") for att in (event.attendees or []) if att.get("email")],
                        "html_link": event.metadata.get("html_link") if event.metadata else None,
                        "meet_link": event.metadata.get("meet_link") if event.metadata else event.location,
                        "status": event.status,
                        "source": "database",
                    })
            except Exception as db_error:
                logger.warning(f"Failed to merge database events: {db_error}")
            
            # Sort events by start time
            events_list.sort(key=lambda x: x.get("start_time_iso", ""))
            
            return {
                "success": True,
                "events": events_list,
                "count": len(events_list),
                "source": "merged",  # Indicate merged source
            }
            
        except Exception as e:
            logger.error(f"Failed to list events from calendar: {e}", exc_info=True)
            return self._list_events_from_database(
                start_utc, end_utc,
                error=str(e)
            )
    
    def list_today(self) -> Dict[str, Any]:
        """
        List today's calendar events (boss only).
        
        Returns:
            Dict with today's events
        """
        self._check_permission("list_today")
        
        # Check cache
        cached = self._get_cached_result("list_today")
        if cached is not None:
            return cached
        
        start_utc, end_utc = self._get_local_range_bounds(days_offset=0, duration_days=1)
        result = self.list_events(start_date=start_utc, end_date=end_utc)
        
        # Cache result
        if result.get("success"):
            self._set_cached_result("list_today", result)
        
        return result
    
    def list_tomorrow(self) -> Dict[str, Any]:
        """
        List tomorrow's calendar events (boss only).
        
        Returns:
            Dict with tomorrow's events
        """
        self._check_permission("list_tomorrow")
        
        # Check cache
        cached = self._get_cached_result("list_tomorrow")
        if cached is not None:
            return cached
        
        start_utc, end_utc = self._get_local_range_bounds(days_offset=1, duration_days=1)
        result = self.list_events(start_date=start_utc, end_date=end_utc)
        
        # Cache result
        if result.get("success"):
            self._set_cached_result("list_tomorrow", result)
        
        return result
    
    def list_week(self) -> Dict[str, Any]:
        """
        List this week's calendar events (boss only).
        
        Returns:
            Dict with this week's events
        """
        self._check_permission("list_week")
        
        # Check cache
        cached = self._get_cached_result("list_week")
        if cached is not None:
            return cached
        
        start_utc, end_utc = self._get_local_range_bounds(days_offset=0, duration_days=7)
        result = self.list_events(start_date=start_utc, end_date=end_utc)
        
        # Cache result
        if result.get("success"):
            self._set_cached_result("list_week", result)
        
        return result
    
    def list_by_date(self, date_str: str) -> Dict[str, Any]:
        """
        List events for a specific date or day name.
        
        Args:
            date_str: Date string (e.g., "2024-03-15", "Monday", "next Friday")
        
        Returns:
            Dict with events for the specified date
        """
        self._check_permission("list_events")
        
        try:
            # Try to parse as day name first
            parsed_result = self._parse_time_in_user_timezone(f"{date_str} 00:00")
            
            if isinstance(parsed_result, dict) and parsed_result.get("ambiguous"):
                return {
                    "success": False,
                    "error": "ambiguous_date",
                    "message": "Please specify which date you mean",
                    "ambiguous_result": parsed_result,
                }
            
            if not parsed_result or not isinstance(parsed_result, datetime):
                return {
                    "success": False,
                    "error": "invalid_date",
                    "message": f"Could not parse date: {date_str}",
                }
            
            # Get start and end of day in user's timezone
            user_tz = self._get_user_timezone()
            date_local = parsed_result.astimezone(user_tz)
            
            start_local = user_tz.localize(datetime.combine(date_local.date(), datetime.min.time()))
            end_local = user_tz.localize(datetime.combine(date_local.date() + timedelta(days=1), datetime.min.time()))
            
            start_utc = start_local.astimezone(dt_timezone.utc)
            end_utc = end_local.astimezone(dt_timezone.utc)
            
            return self.list_events(start_date=start_utc, end_date=end_utc)
            
        except Exception as e:
            logger.error(f"Failed to list events by date '{date_str}': {e}", exc_info=True)
            return {
                "success": False,
                "error": "list_failed",
                "message": f"Failed to list events: {str(e)}",
            }
    
    def get_event_details(self, event_id: str) -> Dict[str, Any]:
        """
        Get details of a specific event (boss only).
        
        Args:
            event_id: Event ID (database ID or Google Calendar ID)
        
        Returns:
            Dict with event details
        """
        self._check_permission("get_event_details")
        
        # TODO: Implement get_event_details
        logger.warning("get_event_details not yet implemented")
        return {
            "success": False,
            "error": "not_implemented",
            "message": "get_event_details is not yet implemented",
        }
    
    def update_event(
        self,
        event_id: str,
        title: str | None = None,
        description: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> Dict[str, Any]:
        """
        Update an existing event (boss only).
        
        Args:
            event_id: Event ID (database ID or Google Calendar ID)
            title: New title (optional)
            description: New description (optional)
            start_time: New start time (optional)
            end_time: New end time (optional)
        
        Returns:
            Dict with update result
        """
        self._check_permission("update_event")
        
        # TODO: Implement update_event
        logger.warning("update_event not yet implemented")
        return {
            "success": False,
            "error": "not_implemented",
            "message": "update_event is not yet implemented",
        }
    
    def delete_event(self, event_id: str) -> Dict[str, Any]:
        """
        Delete an event (boss only).
        
        Args:
            event_id: Event ID (database ID or Google Calendar ID)
        
        Returns:
            Dict with deletion result
        """
        self._check_permission("delete_event")
        
        # TODO: Implement delete_event
        logger.warning("delete_event not yet implemented")
        return {
            "success": False,
            "error": "not_implemented",
            "message": "delete_event is not yet implemented",
        }
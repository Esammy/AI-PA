"""
Calendar Tool - Provides calendar operations with access control.

Wraps CalendarAgent methods and enforces permission-based access.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List

import pytz
from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class CalendarTool(BaseTool):
    """
    Calendar Tool for managing calendar events and availability.
    
    Provides access to calendar operations with permission-based control:
    - Public: Can only check availability and book events
    - Boss: Can list, read, create, update, and delete events
    """
    
    # ✅ OPTIMIZATION: Simple cache for calendar queries (class-level to share across instances)
    _cache = {}
    _cache_ttl = 30  # 30 seconds cache
    
    def __init__(self, tenant, access_level: str = BaseTool.ACCESS_PUBLIC):
        super().__init__(tenant, access_level)
        
        # Initialize calendar agent lazily (only when needed)
        self._calendar_agent = None
    
    def _get_cache_key(self, method_name: str) -> str:
        """Generate cache key for tenant + method."""
        from django.utils import timezone
        # Include current date and hour to invalidate cache appropriately
        # For "today" queries, we want fresh data, so include full datetime
        now = timezone.now()
        # For list_today, include the date to ensure we get today's events, not yesterday's
        if method_name in ["list_today", "list_tomorrow"]:
            # Include date and hour for these methods
            cache_time = now.strftime("%Y-%m-%d-%H")
        else:
            # For other methods, hourly cache is fine
            cache_time = now.strftime("%Y-%m-%d-%H")
        return f"{self.tenant.id}:{method_name}:{cache_time}"
    
    def _get_cached_result(self, method_name: str):
        """Get cached result if available and not expired."""
        from django.utils import timezone
        cache_key = self._get_cache_key(method_name)
        
        if cache_key in self._cache:
            cached_data, cached_time = self._cache[cache_key]
            age = (timezone.now() - cached_time).total_seconds()
            if age < self._cache_ttl:
                logger.debug(f"Cache hit for {method_name}")
                return cached_data
            else:
                # Expired, remove from cache
                del self._cache[cache_key]
        
        return None
    
    def _set_cached_result(self, method_name: str, result: Dict[str, Any]):
        """Cache result with timestamp."""
        from django.utils import timezone
        cache_key = self._get_cache_key(method_name)
        self._cache[cache_key] = (result, timezone.now())
        
        # Clean old cache entries (keep only last 100)
        if len(self._cache) > 100:
            # Remove oldest entries
            sorted_items = sorted(self._cache.items(), key=lambda x: x[1][1])
            for key, _ in sorted_items[:-100]:
                del self._cache[key]
    
    def _invalidate_cache(self):
        """Invalidate all cache for this tenant (e.g., after booking)."""
        keys_to_remove = [k for k in self._cache.keys() if k.startswith(f"{self.tenant.id}:")]
        for key in keys_to_remove:
            del self._cache[key]

    def _normalize_range_to_utc(self, start_date: datetime | None, end_date: datetime | None) -> tuple[datetime, datetime]:
        """Ensure start/end datetimes are timezone-aware and converted to UTC."""
        from django.utils import timezone as django_timezone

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
        
        FIXED: Ensures "today" means today in WAT (user's timezone), not server timezone.
        
        This ensures "today" means today in the user's timezone, not server timezone.
        """
        from django.utils import timezone as django_timezone

        user_tz = self.calendar_agent._get_user_timezone()
        
        # Get current time in UTC, then convert to user's timezone
        now_utc = django_timezone.now()
        now_local = now_utc.astimezone(user_tz)
        
        logger.debug(f"Current UTC time: {now_utc.strftime('%Y-%m-%d %H:%M:%S %Z')}")
        logger.debug(f"Current local time ({user_tz.zone}): {now_local.strftime('%Y-%m-%d %H:%M:%S %Z')}")
        
        # Calculate the target date in user's timezone
        target_date_local = now_local + timedelta(days=days_offset)
        
        # Set to start of day (midnight) in user's timezone
        start_local = target_date_local.replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        
        # End is start + duration
        end_local = start_local + timedelta(days=duration_days)
        
        # Convert back to UTC for Google Calendar API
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
        from tenancy.models import CalendarEvent
        from django.utils import timezone as django_timezone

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

            user_tz = self.calendar_agent._get_user_timezone()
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
    
    @property
    def calendar_agent(self):
        """Lazy initialization of calendar agent."""
        if self._calendar_agent is None:
            from agents.calendar_agent import CalendarAgent
            self._calendar_agent = CalendarAgent(tenant=self.tenant)
        return self._calendar_agent
    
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
        
        # Use calendar agent with routing context
        context = {
            "calendar_routing": {
                "use_restricted": self.access_level == self.ACCESS_PUBLIC
            },
            "agent_role": "boss_assistant" if self.access_level == self.ACCESS_BOSS else "public_assistant",
        }
        
        result = self.calendar_agent.execute(
            {
                "action": "check_availability",
                "preferred_times": preferred_times,
                "duration_minutes": duration_minutes,
            },
            context=context,
        )
        
        return result
    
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
            meeting_purpose: Purpose/subject of the meeting
            preferred_times: List of preferred time slots
            duration_minutes: Meeting duration in minutes (default: 30)
            contact_phone: Optional phone number
        
        Returns:
            Dict with success status and meeting details
        """
        self._check_permission("book_event")
        
        logger.info(f"Booking event: {meeting_purpose} for {contact_name}")
        
        # Use calendar agent with routing context
        context = {
            "calendar_routing": {
                "use_restricted": self.access_level == self.ACCESS_PUBLIC
            },
            "agent_role": "boss_assistant" if self.access_level == self.ACCESS_BOSS else "public_assistant",
        }
        
        result = self.calendar_agent.execute(
            {
                "action": "book_meeting",
                "contact_name": contact_name,
                "contact_email": contact_email,
                "contact_phone": contact_phone,
                "meeting_purpose": meeting_purpose,
                "preferred_times": preferred_times,
                "duration_minutes": duration_minutes,
            },
            context=context,
        )
        
        return result
    
    def list_events(
        self,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        max_results: int = 10,
    ) -> Dict[str, Any]:
        """
        List calendar events in a date range from Google Calendar.
        
        Args:
            start_date: Start date (defaults to now)
            end_date: End date (defaults to 7 days from now)
            max_results: Maximum number of events to return
        
        Returns:
            Dict with success status and list of events
        """
        self._check_permission("list_events")
        
        from django.utils import timezone as django_timezone
        from tenancy.models import ServiceConnection

        start_utc, end_utc = self._normalize_range_to_utc(start_date, end_date)
        logger.info(f"Listing events from {start_utc} to {end_utc}")

        try:
            # Check if calendar is connected
            service_connection = ServiceConnection.objects.for_tenant(self.tenant).filter(
                service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
                is_active=True,
            ).first()
            
            if not service_connection:
                return self._list_events_from_database(
                    start_utc,
                    end_utc,
                    warning="Google Calendar is not connected. Showing locally stored events.",
                )
            
            # Get calendar service
            if not self.calendar_agent.oauth_service:
                return self._list_events_from_database(
                    start_utc,
                    end_utc,
                    warning="Calendar OAuth service unavailable. Showing locally stored events.",
                )
            
            calendar_service = self.calendar_agent.oauth_service.get_calendar_service(service_connection)
            calendar_id = self.calendar_agent._resolve_calendar_id(service_connection)
            
            # Format times for Google Calendar API (RFC3339 format with Z suffix for UTC)
            # FIXED: Ensure proper UTC conversion for WAT timezone
            if start_utc.tzinfo is None:
                start_utc = pytz.UTC.localize(start_utc)
            if end_utc.tzinfo is None:
                end_utc = pytz.UTC.localize(end_utc)
            
            # Convert to UTC if not already (critical for WAT users)
            start_utc = start_utc.astimezone(pytz.UTC)
            end_utc = end_utc.astimezone(pytz.UTC)
            
            time_min = start_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
            time_max = end_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
            
            logger.debug(f"Google Calendar API query (UTC): timeMin={time_min}, timeMax={time_max}")
            logger.debug(f"User timezone: {self.calendar_agent._get_user_timezone().zone}")
            
            # Fetch events from Google Calendar
            events_result = calendar_service.events().list(
                calendarId=calendar_id,
                timeMin=time_min,
                timeMax=time_max,
                maxResults=max_results,
                singleEvents=True,
                orderBy='startTime'
            ).execute()
            
            events = events_result.get('items', [])
            
            # Format events for response
            events_list = []
            user_tz = self.calendar_agent._get_user_timezone()
            
            for event in events:
                start_info = event.get('start', {})
                end_info = event.get('end', {})
                
                # Parse start and end times
                from dateutil import parser
                
                # Google Calendar returns 'dateTime' for timed events, 'date' for all-day events
                start_str = start_info.get('dateTime') or start_info.get('date')
                end_str = end_info.get('dateTime') or end_info.get('date')
                
                if not start_str or not end_str:
                    logger.warning(f"Event {event.get('id')} missing start/end time, skipping")
                    continue
                
                # Parse the datetime strings
                start_dt = parser.isoparse(start_str)
                end_dt = parser.isoparse(end_str)
                
                # Ensure timezone-aware (Google Calendar should always return timezone-aware for dateTime)
                # But all-day events (date only) are naive and represent midnight in the calendar's timezone
                if django_timezone.is_naive(start_dt):
                    # All-day event - treat as midnight in user's timezone
                    start_dt = user_tz.localize(start_dt)
                    end_dt = user_tz.localize(end_dt)
                
                # Convert to user's timezone for display
                start_local = start_dt.astimezone(user_tz)
                end_local = end_dt.astimezone(user_tz)
                
                # Log for debugging timezone conversion
                logger.debug(f"Event '{event.get('summary', 'Untitled')}': "
                           f"UTC: {start_dt.strftime('%Y-%m-%d %H:%M:%S %Z')} → "
                           f"{user_tz.zone}: {start_local.strftime('%Y-%m-%d %H:%M:%S %Z')}")
                
                events_list.append({
                    "id": event.get('id'),
                    "title": event.get('summary', 'Untitled'),
                    "description": event.get('description', ''),
                    "start_time": start_local.strftime("%Y-%m-%d %I:%M %p"),
                    "end_time": end_local.strftime("%Y-%m-%d %I:%M %p"),
                    "start_time_iso": start_dt.isoformat(),
                    "end_time_iso": end_dt.isoformat(),
                    "timezone": user_tz.zone,
                    "attendees": [att.get('email') for att in event.get('attendees', [])],
                    "location": event.get('location', ''),
                    "status": event.get('status', 'confirmed'),
                })
            
            logger.info(f"Found {len(events_list)} events from Google Calendar")
            
            return {
                "success": True,
                "events": events_list,
                "count": len(events_list),
                "source": "google",
            }
            
        except Exception as e:
            logger.error(f"Error listing events from Google Calendar: {e}", exc_info=True)
            return self._list_events_from_database(
                start_utc,
                end_utc,
                warning="Google Calendar request failed. Showing locally stored events.",
                error=str(e),
            )
    
    def list_today(self) -> Dict[str, Any]:
        """
        List today's calendar events.
        
        FIXED: Uses WAT timezone to determine "today"
        
        Returns:
            Dict with success status and list of today's events
        """
        self._check_permission("list_today")
        
        # Check cache first
        cached = self._get_cached_result("list_today")
        if cached:
            logger.info("Using cached result for today's events")
            return cached
        
        logger.info("Listing today's events")
        
        # Get today's date range in user's timezone (WAT), then convert to UTC
        start_utc, end_utc = self._get_local_range_bounds(days_offset=0, duration_days=1)
        
        # Log the date range for debugging
        user_tz = self.calendar_agent._get_user_timezone()
        start_local = start_utc.astimezone(user_tz)
        end_local = end_utc.astimezone(user_tz)
        logger.info(
            f"Today's range in {user_tz.zone}: {start_local.strftime('%Y-%m-%d %H:%M:%S %Z')} "
            f"to {end_local.strftime('%Y-%m-%d %H:%M:%S %Z')}"
        )
        logger.info(
            f"Today's range in UTC: {start_utc.strftime('%Y-%m-%d %H:%M:%S %Z')} "
            f"to {end_utc.strftime('%Y-%m-%d %H:%M:%S %Z')}"
        )
        
        result = self.list_events(start_date=start_utc, end_date=end_utc)
        
        # Cache the result
        if result.get("success"):
            self._set_cached_result("list_today", result)
        
        return result
    
    def list_tomorrow(self) -> Dict[str, Any]:
        """
        List tomorrow's calendar events.
        
        FIXED: Uses WAT timezone to determine "tomorrow"
        
        Returns:
            Dict with success status and list of tomorrow's events
        """
        self._check_permission("list_tomorrow")
        
        # Check cache first
        cached = self._get_cached_result("list_tomorrow")
        if cached:
            logger.info("Using cached result for tomorrow's events")
            return cached
        
        logger.info("Listing tomorrow's events")
        
        # Get tomorrow's date range in user's timezone (WAT)
        start_utc, end_utc = self._get_local_range_bounds(days_offset=1, duration_days=1)
        
        # Log for debugging
        user_tz = self.calendar_agent._get_user_timezone()
        start_local = start_utc.astimezone(user_tz)
        logger.info(f"Tomorrow's date in {user_tz.zone}: {start_local.strftime('%Y-%m-%d')}")
        
        result = self.list_events(start_date=start_utc, end_date=end_utc)
        
        # Cache the result
        if result.get("success"):
            self._set_cached_result("list_tomorrow", result)
        
        return result
    
    def list_by_date(
        self,
        date_str: str,
        max_results: int = 50,
    ) -> Dict[str, Any]:
        """
        List calendar events for a specific date or day name.
        
        Supports:
        - Day names: "Monday", "Tuesday", "Wednesday", etc.
        - Specific dates: "29/12/2025", "2025-12-29", "December 29, 2025"
        - Relative dates: "today", "tomorrow"
        
        Args:
            date_str: Date string to parse (day name or date format)
            max_results: Maximum number of events to return
        
        Returns:
            Dict with success status and list of events
        """
        self._check_permission("list_events")
        
        from django.utils import timezone as django_timezone
        
        try:
            # Use calendar_agent's parsing method to handle day names and dates
            parsed_result = self.calendar_agent._parse_time_in_user_timezone(date_str)
            
            if isinstance(parsed_result, dict) and parsed_result.get("ambiguous"):
                # Ambiguous date - return error asking for clarification
                return {
                    "success": False,
                    "error": "ambiguous_date",
                    "message": f"Please clarify which {parsed_result.get('day_name', 'date')} you mean.",
                    "options": parsed_result.get("dates", []),
                }
            
            if not parsed_result or not isinstance(parsed_result, datetime):
                # Try to parse as a specific date format
                from dateutil import parser
                try:
                    parsed_result = parser.parse(date_str)
                    if django_timezone.is_naive(parsed_result):
                        user_tz = self.calendar_agent._get_user_timezone()
                        parsed_result = user_tz.localize(parsed_result)
                    else:
                        parsed_result = parsed_result.astimezone(pytz.UTC)
                except Exception as e:
                    logger.warning(f"Failed to parse date string '{date_str}': {e}")
                    return {
                        "success": False,
                        "error": f"Could not parse date: {date_str}. Please use a day name (e.g., 'Monday') or date (e.g., '29/12/2025').",
                    }
            
            # parsed_result is now a datetime in UTC (from _parse_time_in_user_timezone)
            # We need to get the date in user's timezone to set the day boundaries correctly
            user_tz = self.calendar_agent._get_user_timezone()
            
            # Convert UTC datetime to user's timezone to get the correct date
            parsed_local = parsed_result.astimezone(user_tz)
            
            # Set start to beginning of that day in user's timezone
            start_local = parsed_local.replace(hour=0, minute=0, second=0, microsecond=0)
            end_local = start_local + timedelta(days=1)
            
            # Convert back to UTC for list_events
            start_utc = start_local.astimezone(pytz.UTC)
            end_utc = end_local.astimezone(pytz.UTC)
            
            logger.info(f"Listing events for date: {date_str} → {start_local.strftime('%Y-%m-%d')} ({user_tz.zone})")
            
            # Use existing list_events method
            return self.list_events(start_date=start_utc, end_date=end_utc, max_results=max_results)
            
        except Exception as e:
            logger.error(f"Error listing events by date '{date_str}': {e}", exc_info=True)
            return {
                "success": False,
                "error": f"Failed to list events for {date_str}: {str(e)}",
            }
    
    def list_week(self) -> Dict[str, Any]:
        """
        List this week's calendar events.
        
        Returns:
            Dict with success status and list of this week's events
        """
        self._check_permission("list_week")
        
        # Check cache first
        cached = self._get_cached_result("list_week")
        if cached:
            logger.info("Using cached result for week's events")
            return cached
        
        logger.info("Listing this week's events")
        
        start_utc, end_utc = self._get_local_range_bounds(days_offset=0, duration_days=7)
        result = self.list_events(start_date=start_utc, end_date=end_utc)
        
        # Cache the result
        if result.get("success"):
            self._set_cached_result("list_week", result)
        
        return result
    
    def get_event_details(self, event_id: str) -> Dict[str, Any]:
        """
        Get details of a specific calendar event.
        
        Args:
            event_id: Event ID (database ID or external ID)
        
        Returns:
            Dict with success status and event details
        """
        self._check_permission("get_event_details")
        
        logger.info(f"Getting event details for: {event_id}")
        
        # TODO: Implement get_event_details in CalendarAgent
        return {
            "success": True,
            "event": {},
            "message": "Event details retrieval not yet implemented in CalendarAgent",
        }
    
    def update_event(
        self,
        event_id: str,
        updates: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Update a calendar event.
        
        Args:
            event_id: Event ID to update
            updates: Dict of fields to update
        
        Returns:
            Dict with success status and updated event details
        """
        self._check_permission("update_event")
        
        logger.info(f"Updating event: {event_id}")
        
        # TODO: Implement update_event in CalendarAgent
        return {
            "success": True,
            "message": "Event update not yet implemented in CalendarAgent",
        }
    
    def delete_event(self, event_id: str) -> Dict[str, Any]:
        """
        Delete a calendar event.
        
        Args:
            event_id: Event ID to delete
        
        Returns:
            Dict with success status
        """
        self._check_permission("delete_event")
        
        logger.info(f"Deleting event: {event_id}")
        
        # TODO: Implement delete_event in CalendarAgent
        return {
            "success": True,
            "message": "Event deletion not yet implemented in CalendarAgent",
        }
    
    def get_tool_schema(self) -> Dict[str, Any]:
        """
        Get tool schema for LLM function calling.
        
        Returns schema with operations available for current access level.
        """
        available_ops = self.get_available_operations()
        
        # Build properties based on available operations
        properties = {}
        
        if "check_availability" in available_ops:
            properties["check_availability"] = {
                "type": "object",
                "description": "Check calendar availability for given time slots",
                "properties": {
                    "preferred_times": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of preferred time strings (e.g., 'tomorrow 2pm', 'next Monday 10am')",
                    },
                    "duration_minutes": {
                        "type": "integer",
                        "description": "Meeting duration in minutes (default: 30)",
                        "default": 30,
                    },
                },
                "required": ["preferred_times"],
            }
        
        if "book_event" in available_ops:
            properties["book_event"] = {
                "type": "object",
                "description": "Book a calendar event",
                "properties": {
                    "contact_name": {"type": "string", "description": "Name of the person booking"},
                    "contact_email": {"type": "string", "description": "Email of the person booking"},
                    "meeting_purpose": {"type": "string", "description": "Purpose/subject of the meeting"},
                    "preferred_times": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of preferred time slots",
                    },
                    "duration_minutes": {
                        "type": "integer",
                        "description": "Meeting duration in minutes (default: 30)",
                        "default": 30,
                    },
                },
                "required": ["contact_name", "contact_email", "meeting_purpose", "preferred_times"],
            }
        
        if "list_events" in available_ops:
            properties["list_events"] = {
                "type": "object",
                "description": "List calendar events in a date range",
                "properties": {
                    "start_date": {"type": "string", "description": "Start date (ISO format)"},
                    "end_date": {"type": "string", "description": "End date (ISO format)"},
                    "max_results": {"type": "integer", "description": "Maximum number of events", "default": 10},
                },
            }
        
        return {
            "name": "calendar",
            "description": "Calendar tool for managing events and checking availability",
            "operations": properties,
        }



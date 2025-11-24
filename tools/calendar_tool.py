"""
Calendar Tool - Provides calendar operations with access control.

Wraps CalendarAgent methods and enforces permission-based access.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List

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
        # Include current hour to invalidate cache hourly
        current_hour = timezone.now().strftime("%Y-%m-%d-%H")
        return f"{self.tenant.id}:{method_name}:{current_hour}"
    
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
        from datetime import timedelta
        from tenancy.models import ServiceConnection
        
        # Set defaults
        if start_date is None:
            start_date = django_timezone.now()
        if end_date is None:
            end_date = start_date + timedelta(days=7)
        
        logger.info(f"Listing events from {start_date} to {end_date}")
        
        try:
            # Check if calendar is connected
            service_connection = ServiceConnection.objects.for_tenant(self.tenant).filter(
                service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
                is_active=True,
            ).first()
            
            if not service_connection:
                return {
                    "success": False,
                    "error": "calendar_not_connected",
                    "message": "Google Calendar is not connected",
                    "events": [],
                }
            
            # Get calendar service
            if not self.calendar_agent.oauth_service:
                return {
                    "success": False,
                    "error": "oauth_service_unavailable",
                    "message": "OAuth service not available",
                    "events": [],
                }
            
            calendar_service = self.calendar_agent.oauth_service.get_calendar_service(service_connection)
            calendar_id = self.calendar_agent._resolve_calendar_id(service_connection)
            
            # Format times for Google Calendar API (RFC3339)
            time_min = start_date.strftime('%Y-%m-%dT%H:%M:%S') + 'Z'
            time_max = end_date.strftime('%Y-%m-%dT%H:%M:%S') + 'Z'
            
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
                start_dt = parser.isoparse(start_info.get('dateTime', start_info.get('date')))
                end_dt = parser.isoparse(end_info.get('dateTime', end_info.get('date')))
                
                # Convert to user's timezone
                if django_timezone.is_aware(start_dt):
                    start_local = start_dt.astimezone(user_tz)
                    end_local = end_dt.astimezone(user_tz)
                else:
                    start_local = user_tz.localize(start_dt)
                    end_local = user_tz.localize(end_dt)
                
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
            }
            
        except Exception as e:
            logger.error(f"Error listing events from Google Calendar: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "events": [],
            }
    
    def list_today(self) -> Dict[str, Any]:
        """
        List today's calendar events.
        
        Returns:
            Dict with success status and list of today's events
        """
        self._check_permission("list_today")
        
        logger.info("Listing today's events")
        
        from django.utils import timezone
        from datetime import timedelta
        
        today_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = today_start + timedelta(days=1)
        
        return self.list_events(start_date=today_start, end_date=today_end)
    
    def list_tomorrow(self) -> Dict[str, Any]:
        """
        List tomorrow's calendar events.
        
        Returns:
            Dict with success status and list of tomorrow's events
        """
        self._check_permission("list_tomorrow")
        
        logger.info("Listing tomorrow's events")
        
        from django.utils import timezone
        from datetime import timedelta
        
        tomorrow_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        tomorrow_end = tomorrow_start + timedelta(days=1)
        
        return self.list_events(start_date=tomorrow_start, end_date=tomorrow_end)
    
    def list_week(self) -> Dict[str, Any]:
        """
        List this week's calendar events.
        
        Returns:
            Dict with success status and list of this week's events
        """
        self._check_permission("list_week")
        
        logger.info("Listing this week's events")
        
        from django.utils import timezone
        from datetime import timedelta
        
        week_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
        week_end = week_start + timedelta(days=7)
        
        return self.list_events(start_date=week_start, end_date=week_end)
    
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



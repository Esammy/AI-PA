"""
Calendar Agent - Handles Google Calendar integration for meeting scheduling.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict

from django.utils import timezone

from tenancy.models import CalendarEvent, Contact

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
        # Google Calendar client will be initialized here (Phase 1 - placeholder)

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

        try:
            if action == "check_availability":
                return self._check_availability(input_data)
            elif action == "book_meeting":
                return self._book_meeting(input_data)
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

    def _check_availability(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Check calendar availability for given time slots."""
        preferred_times = input_data.get("preferred_times", [])
        
        # Placeholder: In production, query Google Calendar API
        # For now, return mock availability
        available_slots = []
        
        # Simple logic: assume slots are available if no conflicts
        # In production, check against Google Calendar
        for time_pref in preferred_times:
            # Parse time preference (simplified - in production use proper date parsing)
            available_slots.append({
                "time": time_pref,
                "available": True,  # Placeholder
            })

        return {
            "success": True,
            "available_slots": available_slots,
        }

    def _book_meeting(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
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

            # TODO: In production, create event in Google Calendar via API
            # For now, just store in database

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


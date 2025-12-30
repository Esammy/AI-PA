"""
Focus Time Service - Phase 2: Automatic Focus Time Blocking

Automatically finds and blocks optimal focus time slots.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, time
from typing import Any, Dict, List

from django.utils import timezone

from agents.calendar_agent import CalendarAgent
from tenancy.models import CalendarEvent, TenantPreference

logger = logging.getLogger(__name__)


class FocusTimeService:
    """Service for automatically blocking focus time."""
    
    def __init__(self, tenant):
        self.tenant = tenant
        self.preferences = self._get_preferences()
    
    def _get_preferences(self) -> TenantPreference | None:
        """Get tenant preferences."""
        try:
            return TenantPreference.objects.get(tenant=self.tenant)
        except TenantPreference.DoesNotExist:
            return None
    
    def analyze_and_block_focus_time(self) -> Dict[str, Any]:
        """
        Automatically find and block focus time.
        
        Returns:
            Dict with created blocks info
        """
        if not self.preferences:
            return {
                "success": False,
                "error": "No preferences found. Please set up preferences first."
            }
        
        # Find recurring free blocks
        free_blocks = self._find_recurring_free_blocks(
            min_duration=self.preferences.deep_work_duration
        )
        
        if not free_blocks:
            return {
                "success": False,
                "error": "No suitable focus time blocks found."
            }
        
        # Score blocks by quality
        scored_blocks = self._score_focus_blocks(free_blocks)
        
        # Select best blocks (top 3)
        best_blocks = sorted(scored_blocks, key=lambda x: x['score'], reverse=True)[:3]
        
        # Create focus time events
        created_events = []
        for block in best_blocks:
            try:
                event = self._create_focus_time_event(block)
                if event:
                    created_events.append(event)
            except Exception as e:
                logger.error(f"Failed to create focus time event: {e}", exc_info=True)
        
        return {
            "success": True,
            "created": len(created_events),
            "blocks": [
                {
                    "day": e.start_at.strftime("%A"),
                    "time": e.start_at.strftime("%I:%M %p"),
                    "duration": int((e.end_at - e.start_at).total_seconds() / 60)
                }
                for e in created_events
            ]
        }
    
    def _find_recurring_free_blocks(self, min_duration: int) -> List[Dict[str, Any]]:
        """Find time blocks that are consistently free."""
        # Analyze last 4 weeks
        start_date = timezone.now() - timedelta(weeks=4)
        end_date = timezone.now()
        
        # Get all meetings in this period
        meetings = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=start_date,
            start_at__lte=end_date,
            status=CalendarEvent.STATUS_SCHEDULED
        )
        
        # Build occupancy map for each day/hour
        occupancy = self._build_occupancy_map(meetings)
        
        # Find blocks that are free 75%+ of the time
        free_blocks = []
        for day in range(5):  # Monday-Friday (0-4)
            for hour in range(9, 18):  # 9am-6pm
                if occupancy[day][hour] < 0.25:  # Free 75%+ of time
                    free_blocks.append({
                        "day": day,
                        "hour": hour,
                        "occupancy": occupancy[day][hour]
                    })
        
        # Merge adjacent hours into blocks
        merged_blocks = self._merge_adjacent_blocks(free_blocks, min_duration // 60)
        
        return merged_blocks
    
    def _build_occupancy_map(self, meetings) -> Dict[int, Dict[int, float]]:
        """Build occupancy map: day -> hour -> occupancy rate (0-1)."""
        occupancy = defaultdict(lambda: defaultdict(int))
        total_weeks = 4
        
        for meeting in meetings:
            day_of_week = meeting.start_at.weekday()  # 0=Monday, 6=Sunday
            hour = meeting.start_at.hour
            
            # Only count weekdays
            if day_of_week < 5:
                occupancy[day_of_week][hour] += 1
        
        # Normalize to occupancy rate
        normalized = {}
        for day in range(5):
            normalized[day] = {}
            for hour in range(24):
                count = occupancy[day][hour]
                normalized[day][hour] = count / total_weeks  # Occupancy rate
        
        return normalized
    
    def _merge_adjacent_blocks(self, blocks: List[Dict], min_hours: int) -> List[Dict]:
        """Merge adjacent hours into continuous blocks."""
        if not blocks:
            return []
        
        # Group by day
        by_day = defaultdict(list)
        for block in blocks:
            by_day[block['day']].append(block)
        
        merged = []
        for day, day_blocks in by_day.items():
            # Sort by hour
            day_blocks.sort(key=lambda x: x['hour'])
            
            # Find continuous sequences
            current_block = None
            for block in day_blocks:
                if current_block is None:
                    current_block = {
                        'day': day,
                        'start_hour': block['hour'],
                        'end_hour': block['hour'] + 1,
                        'occupancy': block['occupancy']
                    }
                elif block['hour'] == current_block['end_hour']:
                    # Extend current block
                    current_block['end_hour'] = block['hour'] + 1
                    current_block['occupancy'] = min(
                        current_block['occupancy'],
                        block['occupancy']
                    )
                else:
                    # Save current block if it meets minimum
                    duration = current_block['end_hour'] - current_block['start_hour']
                    if duration >= min_hours:
                        merged.append(current_block)
                    
                    # Start new block
                    current_block = {
                        'day': day,
                        'start_hour': block['hour'],
                        'end_hour': block['hour'] + 1,
                        'occupancy': block['occupancy']
                    }
            
            # Save last block if it meets minimum
            if current_block:
                duration = current_block['end_hour'] - current_block['start_hour']
                if duration >= min_hours:
                    merged.append(current_block)
        
        return merged
    
    def _score_focus_blocks(self, blocks: List[Dict]) -> List[Dict]:
        """Score blocks by quality for focus work."""
        scored = []
        
        for block in blocks:
            score = 100  # Start with perfect score
            
            hour = block['start_hour']
            day = block['day']
            duration = block['end_hour'] - block['start_hour']
            
            # Prefer morning if high morning energy
            if self.preferences and self.preferences.energy_pattern.get('morning') == 'high' and hour < 12:
                score += 20
            
            # Prefer afternoon if high afternoon energy
            if self.preferences and self.preferences.energy_pattern.get('afternoon') == 'high' and 12 <= hour < 17:
                score += 20
            
            # Prefer longer blocks
            score += duration * 2
            
            # Prefer blocks with low historical occupancy
            score += (1 - block['occupancy']) * 30
            
            # Prefer specific days if configured
            day_names = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday']
            day_name = day_names[day] if day < 5 else 'unknown'
            if self.preferences and self.preferences.no_meeting_days and day_name in self.preferences.no_meeting_days:
                score += 40
            
            block['score'] = score
            scored.append(block)
        
        return scored
    
    def _create_focus_time_event(self, block: Dict) -> CalendarEvent | None:
        """Create a focus time event."""
        # Calculate next occurrence
        today = timezone.now().date()
        days_ahead = (block['day'] - today.weekday()) % 7
        if days_ahead == 0:
            # If today is the day, check if time has passed
            now = timezone.now()
            block_time = datetime.combine(today, time(hour=block['start_hour']))
            if timezone.is_naive(block_time):
                block_time = timezone.make_aware(block_time)
            
            if block_time <= now:
                days_ahead = 7  # Schedule for next week
        
        next_occurrence = today + timedelta(days=days_ahead)
        
        start_time = timezone.make_aware(
            datetime.combine(next_occurrence, time(hour=block['start_hour']))
        )
        end_time = timezone.make_aware(
            datetime.combine(next_occurrence, time(hour=block['end_hour']))
        )
        
        # Check if this time slot is already booked
        existing = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__lt=end_time,
            end_at__gt=start_time,
            status=CalendarEvent.STATUS_SCHEDULED
        ).exists()
        
        if existing:
            logger.info(f"Focus time slot {start_time} is already booked, skipping")
            return None
        
        event = CalendarEvent.objects.create(
            tenant=self.tenant,
            title="🎯 Focus Time",
            purpose="Deep work block - automatically scheduled",
            start_at=start_time,
            end_at=end_time,
            status=CalendarEvent.STATUS_SCHEDULED,
            # Set required JSON fields to empty lists to avoid validation errors
            related_documents=[],
            action_items=[],
            key_decisions=[],
            metadata={
                "type": "focus_time",
                "auto_created": True,
                "recurring": True
            }
        )
        
        # Also create in Google Calendar if connected
        try:
            from tenancy.models import ServiceConnection
            service_connection = ServiceConnection.objects.filter(
                tenant=self.tenant,
                service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
                is_active=True
            ).first()
            
            if service_connection:
                calendar_agent = CalendarAgent(self.tenant)
                attendee_email = getattr(self.tenant, "primary_contact_email", None)
                if not attendee_email:
                    tenant_metadata = getattr(self.tenant, "metadata", {}) or {}
                    attendee_email = tenant_metadata.get("default_calendar_email")

                if not attendee_email:
                    logger.info("No attendee email configured for tenant. Skipping Google Calendar focus event.")
                elif hasattr(calendar_agent, '_create_google_calendar_event_direct'):
                    calendar_agent._create_google_calendar_event_direct(
                        service_connection=service_connection,
                        title=event.title,
                        description=event.purpose,
                        start_time=start_time,
                        end_time=end_time,
                        attendee_email=attendee_email,
                    )
        except Exception as e:
            logger.warning(f"Failed to create focus time in Google Calendar: {e}", exc_info=True)
        
        return event


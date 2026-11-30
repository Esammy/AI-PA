"""
Conflict Analyzer Service - Phase 1: Intelligent Conflict Detection & Warnings

Analyzes potential booking conflicts and provides intelligent warnings.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List

from django.utils import timezone

from tenancy.models import CalendarEvent, TenantPreference

logger = logging.getLogger(__name__)


class ConflictAnalyzer:
    """Analyze booking conflicts and provide intelligent warnings."""
    
    def __init__(self, tenant):
        self.tenant = tenant
        self.preferences = self._get_preferences()
    
    def _get_preferences(self) -> TenantPreference | None:
        """Get tenant preferences, creating default if needed."""
        prefs, _ = TenantPreference.objects.get_or_create(
            tenant=self.tenant,
            defaults={
                'work_start_time': '09:00',
                'work_end_time': '17:00',
                'buffer_time_minutes': 15,
            }
        )
        return prefs
    
    def analyze_booking_impact(
        self,
        proposed_time: datetime,
        duration_minutes: int,
        user_prefs: TenantPreference | None = None
    ) -> Dict[str, Any]:
        """
        Analyze potential issues with proposed booking.
        
        Args:
            proposed_time: Proposed meeting start time
            duration_minutes: Meeting duration in minutes
            user_prefs: Optional preferences override
        
        Returns:
            Dict with conflicts, warnings, and recommendations
        """
        if user_prefs is None:
            user_prefs = self.preferences
        
        conflicts = []
        warnings = []
        
        # Calculate meeting end time
        proposed_end = proposed_time + timedelta(minutes=duration_minutes)
        
        # 1. Check back-to-back meetings
        adjacent_events = self._get_adjacent_events(proposed_time, proposed_end)
        
        if adjacent_events['before']:
            buffer_before = (proposed_time - adjacent_events['before'].end_at).total_seconds() / 60
            if buffer_before < user_prefs.buffer_time_minutes:
                warnings.append({
                    "type": "no_buffer_before",
                    "message": f"No break before this meeting. Previous meeting ends at {adjacent_events['before'].end_at.strftime('%I:%M %p')}",
                    "severity": "medium",
                    "buffer_minutes": int(buffer_before)
                })
        
        if adjacent_events['after']:
            buffer_after = (adjacent_events['after'].start_at - proposed_end).total_seconds() / 60
            if buffer_after < user_prefs.buffer_time_minutes:
                warnings.append({
                    "type": "no_buffer_after",
                    "message": f"No break after this meeting. Next meeting starts at {adjacent_events['after'].start_at.strftime('%I:%M %p')}",
                    "severity": "medium",
                    "buffer_minutes": int(buffer_after)
                })
        
        # 2. Check daily meeting load
        daily_meetings = self._count_meetings_on_day(self._local(proposed_time)[1].date())
        if user_prefs.max_meetings_per_day and daily_meetings >= user_prefs.max_meetings_per_day:
            warnings.append({
                "type": "meeting_overload",
                "message": f"This would be your {daily_meetings + 1}th meeting today. Consider rescheduling.",
                "severity": "high",
                "current_count": daily_meetings,
                "max_allowed": user_prefs.max_meetings_per_day
            })
        
        # 3. Check lunch time conflict
        if self._overlaps_lunch(proposed_time, proposed_end, user_prefs):
            conflicts.append({
                "type": "lunch_conflict",
                "message": "This meeting overlaps with your lunch time",
                "severity": "high",
                "lunch_start": str(user_prefs.lunch_time_start),
                "lunch_end": str(user_prefs.lunch_time_end)
            })
        
        # 4. Check focus time conflict
        if self._overlaps_focus_time(proposed_time, proposed_end, user_prefs):
            conflicts.append({
                "type": "focus_time_conflict",
                "message": "This overlaps with your scheduled focus time",
                "severity": "high"
            })
        
        # 5. Check work hours
        if not self._within_work_hours(proposed_time, proposed_end, user_prefs):
            warnings.append({
                "type": "outside_work_hours",
                "message": f"Meeting is outside your work hours ({user_prefs.work_start_time} - {user_prefs.work_end_time})",
                "severity": "low"
            })
        
        # 6. Check no-meeting days
        day_name = proposed_time.strftime("%A").lower()
        if day_name in (user_prefs.no_meeting_days or []):
            conflicts.append({
                "type": "no_meeting_day",
                "message": f"{day_name.title()} is set as a no-meeting day",
                "severity": "high"
            })
        
        # 7. Check energy level
        energy_score = self._get_energy_score(proposed_time, user_prefs)
        if energy_score < 0.3:  # Low energy time
            warnings.append({
                "type": "low_energy_time",
                "message": f"Based on your patterns, {proposed_time.strftime('%I:%M %p')} is typically a low-energy time for you",
                "severity": "low",
                "suggestion": "Consider morning slots instead",
                "energy_score": energy_score
            })
        
        return {
            "conflicts": conflicts,
            "warnings": warnings,
            "recommended": len(conflicts) == 0 and len([w for w in warnings if w['severity'] == 'high']) == 0,
            "score": self._calculate_booking_score(conflicts, warnings)
        }
    
    def _get_adjacent_events(self, start_time: datetime, end_time: datetime) -> Dict[str, Any]:
        """Get events immediately before and after proposed time."""
        # Get events on the same day
        day_start = start_time.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        
        events = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=day_start,
            start_at__lt=day_end,
            status=CalendarEvent.STATUS_SCHEDULED
        ).order_by('start_at')
        
        before_event = None
        after_event = None
        
        for event in events:
            if event.end_at <= start_time:
                before_event = event
            elif event.start_at >= end_time:
                after_event = event
                break
        
        return {
            "before": before_event,
            "after": after_event
        }
    
    def _local(self, dt: datetime):
        """Return (tenant tz, dt converted to tenant-local time)."""
        tz = self.tenant.get_timezone()
        return tz, timezone.localtime(dt, tz) if timezone.is_aware(dt) else tz.localize(dt)

    # Lunch, focus and work hours are wall-clock times in the tenant's
    # timezone; comparing them as UTC times flagged/missed the wrong meetings
    # for every non-UTC tenant.

    def _count_meetings_on_day(self, date: datetime.date) -> int:
        """Count scheduled meetings on a given (tenant-local) day."""
        tz = self.tenant.get_timezone()
        day_start = tz.localize(datetime.combine(date, datetime.min.time()))
        day_end = tz.localize(datetime.combine(date + timedelta(days=1), datetime.min.time()))
        
        return CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=day_start,
            start_at__lt=day_end,
            status=CalendarEvent.STATUS_SCHEDULED
        ).count()
    
    def _overlaps_lunch(self, start_time: datetime, end_time: datetime, prefs: TenantPreference) -> bool:
        """Check if meeting overlaps with lunch time."""
        tz, local_start = self._local(start_time)
        lunch_start = tz.localize(datetime.combine(local_start.date(), prefs.lunch_time_start))
        lunch_end = tz.localize(datetime.combine(local_start.date(), prefs.lunch_time_end))
        
        # Check overlap
        return (start_time < lunch_end and end_time > lunch_start)
    
    def _overlaps_focus_time(self, start_time: datetime, end_time: datetime, prefs: TenantPreference) -> bool:
        """Check if meeting overlaps with scheduled focus time."""
        tz, local_start = self._local(start_time)
        day_name = local_start.strftime("%A").lower()
        
        for focus_block in (prefs.focus_time_blocks or []):
            if focus_block.get('day', '').lower() == day_name:
                focus_start = tz.localize(datetime.combine(local_start.date(), datetime.strptime(focus_block['start'], '%H:%M').time()))
                focus_end = tz.localize(datetime.combine(local_start.date(), datetime.strptime(focus_block['end'], '%H:%M').time()))
                
                if (start_time < focus_end and end_time > focus_start):
                    return True
        
        return False
    
    def _within_work_hours(self, start_time: datetime, end_time: datetime, prefs: TenantPreference) -> bool:
        """Check if meeting is within work hours."""
        tz, local_start = self._local(start_time)
        work_start = tz.localize(datetime.combine(local_start.date(), prefs.work_start_time))
        work_end = tz.localize(datetime.combine(local_start.date(), prefs.work_end_time))
        
        return start_time >= work_start and end_time <= work_end
    
    def _get_energy_score(self, proposed_time: datetime, prefs: TenantPreference) -> float:
        """Get energy score for proposed time based on learned patterns."""
        hour = proposed_time.hour
        hour_key = str(hour)
        
        # Get preference score for this hour (0-1 scale)
        hour_preference = prefs.preferred_meeting_times.get(hour_key, 0.5)
        
        # Also check energy pattern
        time_of_day = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
        energy_level = prefs.energy_pattern.get(time_of_day, "medium")
        
        # Convert to score
        energy_scores = {"high": 0.8, "medium": 0.5, "low": 0.2}
        energy_score = energy_scores.get(energy_level, 0.5)
        
        # Combine both factors
        return (hour_preference * 0.6 + energy_score * 0.4)
    
    def _calculate_booking_score(self, conflicts: List[Dict], warnings: List[Dict]) -> int:
        """Calculate overall booking score (0-100)."""
        score = 100
        
        # Deduct for conflicts
        for conflict in conflicts:
            if conflict['severity'] == 'high':
                score -= 30
            else:
                score -= 15
        
        # Deduct for warnings
        for warning in warnings:
            if warning['severity'] == 'high':
                score -= 20
            elif warning['severity'] == 'medium':
                score -= 10
            else:
                score -= 5
        
        return max(0, min(100, score))



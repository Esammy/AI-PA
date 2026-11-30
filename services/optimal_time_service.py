"""
Optimal Time Service - Phase 2: Intelligent Time Suggestions

Suggests optimal meeting times based on multiple factors.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List

from django.utils import timezone

from agents.calendar_agent import CalendarAgent
from tenancy.models import CalendarEvent, TenantPreference

logger = logging.getLogger(__name__)


class OptimalTimeService:
    """Service for suggesting optimal meeting times."""
    
    def __init__(self, tenant):
        self.tenant = tenant
        self.preferences = self._get_preferences()
        self.calendar_agent = CalendarAgent(tenant)
    
    def _get_preferences(self) -> TenantPreference | None:
        """Get tenant preferences."""
        try:
            return TenantPreference.objects.get(tenant=self.tenant)
        except TenantPreference.DoesNotExist:
            return None
    
    def suggest_optimal_times(
        self,
        duration_minutes: int,
        days_ahead: int = 7
    ) -> List[Dict[str, Any]]:
        """
        Suggest best meeting times based on multiple factors.
        
        Args:
            duration_minutes: Meeting duration in minutes
            days_ahead: How many days ahead to look
        
        Returns:
            List of scored time suggestions
        """
        # Get available slots
        available_slots = self._get_available_slots(duration_minutes, days_ahead)
        
        if not available_slots:
            return []
        
        # Score each slot
        scored_slots = []
        for slot in available_slots:
            score = self._calculate_slot_score(slot, duration_minutes)
            reasons = self._get_score_reasons(slot, score)
            
            scored_slots.append({
                "time": slot.isoformat(),
                "formatted": self._format_time_for_user(slot),
                "score": score,
                "reasons": reasons
            })
        
        # Return top 5 suggestions
        top_suggestions = sorted(scored_slots, key=lambda x: x['score'], reverse=True)[:5]
        
        return top_suggestions
    
    def _get_available_slots(self, duration_minutes: int, days_ahead: int) -> List[datetime]:
        """Get available time slots."""
        slots = []
        now = timezone.now()
        end_date = now + timedelta(days=days_ahead)
        
        # Get work hours
        work_start = 9  # Default
        work_end = 17  # Default
        
        if self.preferences:
            work_start = self.preferences.work_start_time.hour
            work_end = self.preferences.work_end_time.hour
        
        # Get all scheduled meetings
        meetings = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=now,
            start_at__lte=end_date,
            status=CalendarEvent.STATUS_SCHEDULED
        ).order_by('start_at')
        
        # Generate slots (every 30 minutes during work hours)
        # Work hours are wall-clock times in the tenant's timezone, not UTC.
        tenant_tz = self.tenant.get_timezone()
        current_date = timezone.localtime(now, tenant_tz).date()
        last_date = timezone.localtime(end_date, tenant_tz).date()
        while current_date <= last_date:
            # Skip weekends if configured
            day_name = current_date.strftime("%A").lower()
            if self.preferences and self.preferences.no_meeting_days and day_name in self.preferences.no_meeting_days:
                current_date += timedelta(days=1)
                continue
            
            # Generate slots for this day
            for hour in range(work_start, work_end):
                for minute in [0, 30]:
                    slot_time = tenant_tz.localize(
                        datetime.combine(current_date, datetime.min.time().replace(hour=hour, minute=minute))
                    )
                    
                    if slot_time <= now:
                        continue
                    
                    slot_end = slot_time + timedelta(minutes=duration_minutes)
                    
                    # Check if slot conflicts with existing meetings
                    conflicts = meetings.filter(
                        start_at__lt=slot_end,
                        end_at__gt=slot_time
                    )
                    
                    if not conflicts.exists():
                        slots.append(slot_time)
            
            current_date += timedelta(days=1)
        
        return slots
    
    def _calculate_slot_score(self, slot: datetime, duration_minutes: int) -> int:
        """Calculate quality score for a time slot (0-100)."""
        if not self.preferences:
            return 50  # Neutral score
        
        score = 50  # Base score
        
        hour = slot.hour
        day_name = slot.strftime("%A").lower()
        
        # 1. Energy level alignment (0-30 points)
        time_of_day = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
        energy_level = self.preferences.energy_pattern.get(time_of_day, "medium")
        energy_scores = {"high": 30, "medium": 20, "low": 5}
        score += energy_scores.get(energy_level, 15)
        
        # 2. Historical preference (0-25 points)
        hour_preference = self.preferences.preferred_meeting_times.get(str(hour), 0.5)
        score += int(hour_preference * 25)
        
        # 3. Buffer time availability (0-20 points)
        has_buffer_before = self._check_buffer_before(slot)
        has_buffer_after = self._check_buffer_after(slot, duration_minutes)
        if has_buffer_before and has_buffer_after:
            score += 20
        elif has_buffer_before or has_buffer_after:
            score += 10
        
        # 4. Daily meeting load (0-15 points)
        meetings_that_day = self._count_meetings_on_day(slot.date())
        if meetings_that_day == 0:
            score += 15  # First meeting of the day
        elif meetings_that_day <= 2:
            score += 10
        elif meetings_that_day <= 4:
            score += 5
        else:
            score -= 10  # Penalize overloaded days
        
        # 5. Lunch time avoidance (0-10 points)
        if self.preferences.lunch_time_start and self.preferences.lunch_time_end:
            lunch_start = self.preferences.lunch_time_start.hour
            lunch_end = self.preferences.lunch_time_end.hour
            if not (lunch_start <= hour < lunch_end):
                score += 10
        
        return max(0, min(100, score))
    
    def _check_buffer_before(self, slot: datetime) -> bool:
        """Check if there's buffer time before this slot."""
        if not self.preferences:
            return True
        
        buffer_minutes = self.preferences.buffer_time_minutes
        buffer_start = slot - timedelta(minutes=buffer_minutes)
        
        conflicts = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__lt=slot,
            end_at__gt=buffer_start,
            status=CalendarEvent.STATUS_SCHEDULED
        )
        
        return not conflicts.exists()
    
    def _check_buffer_after(self, slot: datetime, duration_minutes: int) -> bool:
        """Check if there's buffer time after this slot."""
        if not self.preferences:
            return True
        
        buffer_minutes = self.preferences.buffer_time_minutes
        slot_end = slot + timedelta(minutes=duration_minutes)
        buffer_end = slot_end + timedelta(minutes=buffer_minutes)
        
        conflicts = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__lt=buffer_end,
            end_at__gt=slot_end,
            status=CalendarEvent.STATUS_SCHEDULED
        )
        
        return not conflicts.exists()
    
    def _count_meetings_on_day(self, date: datetime.date) -> int:
        """Count scheduled meetings on a given day."""
        tenant_tz = self.tenant.get_timezone()
        day_start = tenant_tz.localize(datetime.combine(date, datetime.min.time()))
        day_end = tenant_tz.localize(datetime.combine(date + timedelta(days=1), datetime.min.time()))
        
        return CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=day_start,
            start_at__lt=day_end,
            status=CalendarEvent.STATUS_SCHEDULED
        ).count()
    
    def _get_score_reasons(self, slot: datetime, score: int) -> List[str]:
        """Get human-readable reasons for the score."""
        reasons = []
        
        if not self.preferences:
            return reasons
        
        hour = slot.hour
        time_of_day = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
        energy_level = self.preferences.energy_pattern.get(time_of_day, "medium")
        
        if energy_level == "high":
            reasons.append(f"High energy {time_of_day} time")
        
        meetings_today = self._count_meetings_on_day(slot.date())
        if meetings_today == 0:
            reasons.append("First meeting of the day")
        elif meetings_today <= 2:
            reasons.append("Light schedule")
        
        if self._check_buffer_before(slot) and self._check_buffer_after(slot, 30):
            reasons.append("Good buffer time")
        
        return reasons
    
    def _format_time_for_user(self, dt: datetime) -> str:
        """Format datetime in user's timezone."""
        try:
            user_tz = self.tenant.get_timezone()
            local_dt = dt.astimezone(user_tz)
            return local_dt.strftime('%A, %B %d at %I:%M %p')
        except Exception:
            return dt.strftime('%A, %B %d at %I:%M %p')


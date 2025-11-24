"""
Preference Learning Service - Phase 1: Learn User Preferences from Behavior

Analyzes historical meeting data to automatically learn and update user preferences.
"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Dict

from django.utils import timezone

from tenancy.models import CalendarEvent, TenantPreference

logger = logging.getLogger(__name__)


class PreferenceLearningService:
    """Learn user preferences from historical behavior."""
    
    def __init__(self, tenant):
        self.tenant = tenant
    
    def analyze_and_update_preferences(self) -> Dict[str, Any]:
        """
        Analyze past 90 days of meetings to learn patterns.
        
        Returns:
            Dict with status, insights, and meetings analyzed
        """
        # Get historical meetings
        cutoff_date = timezone.now() - timedelta(days=90)
        
        meetings = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=cutoff_date,
            start_at__lte=timezone.now(),
            status=CalendarEvent.STATUS_SCHEDULED
        ).order_by('start_at')
        
        if meetings.count() < 10:
            return {
                "status": "insufficient_data",
                "message": f"Need at least 10 meetings to learn patterns. Found {meetings.count()}.",
                "meetings_analyzed": meetings.count()
            }
        
        # Get or create preferences
        preferences, created = TenantPreference.objects.get_or_create(
            tenant=self.tenant,
            defaults={
                'work_start_time': '09:00',
                'work_end_time': '17:00',
                'buffer_time_minutes': 15,
            }
        )
        
        insights = {}
        
        # 1. Learn work hours
        work_hours = self._analyze_work_hours(meetings)
        if work_hours:
            preferences.work_start_time = work_hours['start']
            preferences.work_end_time = work_hours['end']
            insights['work_hours'] = f"Detected work hours: {work_hours['start']} - {work_hours['end']}"
        
        # 2. Learn preferred meeting times (energy pattern)
        time_preferences = self._analyze_meeting_time_preferences(meetings)
        preferences.preferred_meeting_times = time_preferences
        preferences.energy_pattern = self._infer_energy_pattern(time_preferences)
        insights['preferred_times'] = "Learned your preferred meeting times"
        
        # 3. Learn buffer time patterns
        buffer_analysis = self._analyze_buffer_times(meetings)
        if buffer_analysis['avg_buffer'] > 0:
            preferences.buffer_time_minutes = buffer_analysis['avg_buffer']
            insights['buffer'] = f"You typically leave {buffer_analysis['avg_buffer']} min between meetings"
        
        # 4. Detect no-meeting patterns
        no_meeting_days = self._detect_no_meeting_days(meetings)
        if no_meeting_days:
            preferences.no_meeting_days = no_meeting_days
            insights['no_meeting_days'] = f"Detected no-meeting days: {', '.join(no_meeting_days)}"
        
        # 5. Learn meeting duration preferences
        duration_analysis = self._analyze_meeting_durations(meetings)
        if duration_analysis:
            preferences.min_meeting_duration = duration_analysis['min']
            preferences.max_meeting_duration = duration_analysis['max']
            insights['durations'] = f"Typical meeting duration: {duration_analysis['min']}-{duration_analysis['max']} minutes"
        
        preferences.save()
        
        return {
            "status": "success",
            "insights": insights,
            "meetings_analyzed": meetings.count(),
            "preferences_updated": True
        }
    
    def _analyze_work_hours(self, meetings) -> Dict[str, str] | None:
        """Determine typical work hours from meeting patterns."""
        meeting_hours = [m.start_at.hour for m in meetings]
        
        if not meeting_hours:
            return None
        
        # Find earliest and latest meeting times
        earliest = min(meeting_hours)
        latest = max(meeting_hours)
        
        # Also check end times
        end_hours = [m.end_at.hour for m in meetings if m.end_at]
        if end_hours:
            latest_end = max(end_hours)
            latest = max(latest, latest_end)
        
        # Round to reasonable work hours
        work_start = max(7, earliest - 1)  # At least 7am
        work_end = min(19, latest + 2)  # At most 7pm
        
        return {
            "start": f"{work_start:02d}:00",
            "end": f"{work_end:02d}:00"
        }
    
    def _analyze_meeting_time_preferences(self, meetings) -> Dict[str, float]:
        """Build heatmap of meeting acceptance by hour."""
        hour_counts = {str(hour): 0 for hour in range(24)}
        
        for meeting in meetings:
            hour = meeting.start_at.hour
            hour_key = str(hour)
            hour_counts[hour_key] = hour_counts.get(hour_key, 0) + 1
        
        # Normalize to 0-1 scale
        max_count = max(hour_counts.values()) if hour_counts.values() else 1
        if max_count == 0:
            return {str(h): 0.5 for h in range(24)}  # Default neutral
        
        return {hour: count / max_count for hour, count in hour_counts.items()}
    
    def _infer_energy_pattern(self, time_preferences: Dict[str, float]) -> Dict[str, str]:
        """Infer energy levels from meeting preferences."""
        # Calculate average preference for each time period
        morning_scores = [time_preferences.get(str(h), 0) for h in range(8, 12)]
        afternoon_scores = [time_preferences.get(str(h), 0) for h in range(12, 17)]
        evening_scores = [time_preferences.get(str(h), 0) for h in range(17, 20)]
        
        morning_avg = sum(morning_scores) / len(morning_scores) if morning_scores else 0.5
        afternoon_avg = sum(afternoon_scores) / len(afternoon_scores) if afternoon_scores else 0.5
        evening_avg = sum(evening_scores) / len(evening_scores) if evening_scores else 0.5
        
        def get_energy_level(score: float) -> str:
            if score > 0.6:
                return "high"
            elif score > 0.3:
                return "medium"
            else:
                return "low"
        
        return {
            "morning": get_energy_level(morning_avg),
            "afternoon": get_energy_level(afternoon_avg),
            "evening": get_energy_level(evening_avg)
        }
    
    def _analyze_buffer_times(self, meetings) -> Dict[str, Any]:
        """Calculate average buffer time between meetings."""
        buffers = []
        
        # Sort by start time
        sorted_meetings = sorted(meetings, key=lambda m: m.start_at)
        
        for i in range(len(sorted_meetings) - 1):
            current_end = sorted_meetings[i].end_at
            next_start = sorted_meetings[i + 1].start_at
            
            if current_end.date() == next_start.date():  # Same day
                buffer_minutes = (next_start - current_end).total_seconds() / 60
                if 0 < buffer_minutes < 120:  # Reasonable buffer (0-2 hours)
                    buffers.append(buffer_minutes)
        
        if not buffers:
            return {"avg_buffer": 15}  # Default
        
        avg_buffer = sum(buffers) / len(buffers)
        return {
            "avg_buffer": int(round(avg_buffer / 5) * 5),  # Round to nearest 5
            "samples": len(buffers)
        }
    
    def _detect_no_meeting_days(self, meetings) -> list:
        """Detect days with consistently no meetings."""
        day_counts = {
            "monday": 0,
            "tuesday": 0,
            "wednesday": 0,
            "thursday": 0,
            "friday": 0,
            "saturday": 0,
            "sunday": 0
        }
        
        if not meetings.exists():
            return []
        
        first_meeting = meetings.first()
        last_meeting = meetings.last()
        total_weeks = (last_meeting.start_at - first_meeting.start_at).days / 7
        
        if total_weeks < 1:
            return []
        
        for meeting in meetings:
            day_name = meeting.start_at.strftime("%A").lower()
            if day_name in day_counts:
                day_counts[day_name] += 1
        
        # If a day has < 20% of expected meetings, consider it a no-meeting day
        no_meeting_days = []
        for day, count in day_counts.items():
            expected_meetings = total_weeks * 0.8  # Expect at least 80% of weeks
            if count < expected_meetings * 0.2:
                no_meeting_days.append(day)
        
        return no_meeting_days
    
    def _analyze_meeting_durations(self, meetings) -> Dict[str, int] | None:
        """Analyze typical meeting durations."""
        durations = []
        
        for meeting in meetings:
            if meeting.end_at and meeting.start_at:
                duration_minutes = (meeting.end_at - meeting.start_at).total_seconds() / 60
                if 15 <= duration_minutes <= 240:  # Reasonable range
                    durations.append(int(duration_minutes))
        
        if not durations:
            return None
        
        # Most common durations
        duration_counts = Counter(durations)
        common_durations = [d for d, _ in duration_counts.most_common(3)]
        
        if not common_durations:
            return None
        
        return {
            "min": min(common_durations),
            "max": max(common_durations)
        }



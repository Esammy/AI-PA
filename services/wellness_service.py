"""
Wellness Service - Phase 2: Break and Hydration Reminders

Monitors meeting schedules and suggests breaks, hydration, and wellness.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List

from django.utils import timezone

from services.notification_service import NotificationService, ScheduledNotification
from tenancy.models import CalendarEvent

logger = logging.getLogger(__name__)


class WellnessService:
    """Service for wellness reminders and break suggestions."""
    
    def __init__(self, tenant):
        self.tenant = tenant
    
    def analyze_and_schedule_wellness_reminders(self) -> Dict[str, Any]:
        """
        Analyze upcoming meetings and schedule wellness reminders.
        
        Returns:
            Dict with scheduled reminders info
        """
        # Get today's meetings
        # "Today" is the tenant's local day, not the UTC day.
        tz = self.tenant.get_timezone()
        today = timezone.localtime(timezone.now(), tz).date()
        today_start = tz.localize(datetime.combine(today, datetime.min.time()))
        today_end = tz.localize(datetime.combine(today + timedelta(days=1), datetime.min.time()))
        
        meetings = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=today_start,
            start_at__lt=today_end,
            status=CalendarEvent.STATUS_SCHEDULED
        ).order_by('start_at')
        
        scheduled_reminders = []
        
        # Check for back-to-back meetings
        for i in range(len(meetings) - 1):
            current = meetings[i]
            next_meeting = meetings[i + 1]
            
            # If less than 15 minutes between meetings
            gap = (next_meeting.start_at - current.end_at).total_seconds() / 60
            if gap < 15:
                # Schedule a break reminder
                reminder_time = current.end_at
                reminder = self._schedule_break_reminder(reminder_time, gap)
                if reminder:
                    scheduled_reminders.append(reminder)
        
        # Check for long meeting days (4+ hours of meetings)
        total_meeting_time = sum(
            (m.end_at - m.start_at).total_seconds() / 3600
            for m in meetings
        )
        
        if total_meeting_time >= 4:
            # Schedule hydration reminder
            if meetings:
                reminder_time = meetings[0].start_at + timedelta(hours=2)
                reminder = self._schedule_hydration_reminder(reminder_time)
                if reminder:
                    scheduled_reminders.append(reminder)
        
        # Check for lunch time conflicts
        lunch_reminder = self._check_lunch_time(meetings)
        if lunch_reminder:
            scheduled_reminders.append(lunch_reminder)
        
        return {
            "scheduled": len(scheduled_reminders),
            "reminders": [
                {
                    "type": r.notification_type,
                    "scheduled_time": r.scheduled_time.isoformat(),
                    "content": r.content[:100] + "..." if len(r.content) > 100 else r.content
                }
                for r in scheduled_reminders
            ]
        }
    
    def _schedule_break_reminder(self, reminder_time: datetime, gap_minutes: float) -> ScheduledNotification | None:
        """Schedule a break reminder between back-to-back meetings."""
        if reminder_time <= timezone.now():
            return None
        
        content = (
            f"⏸️ Quick break reminder!\n\n"
            f"You have {int(gap_minutes)} minutes between meetings. "
            f"Take a moment to stretch, hydrate, or grab a snack.\n\n"
            f"Your next meeting starts soon!"
        )
        
        try:
            notification_service = NotificationService(self.tenant)
            reminder = ScheduledNotification.objects.create(
                tenant=self.tenant,
                notification_type=ScheduledNotification.NOTIFICATION_WELLNESS,
                scheduled_time=reminder_time,
                content=content,
                subject="⏸️ Break Reminder",
                channel=ScheduledNotification.CHANNEL_EMAIL,
            )
            return reminder
        except Exception as e:
            logger.error(f"Failed to schedule break reminder: {e}", exc_info=True)
            return None
    
    def _schedule_hydration_reminder(self, reminder_time: datetime) -> ScheduledNotification | None:
        """Schedule a hydration reminder for long meeting days."""
        if reminder_time <= timezone.now():
            return None
        
        content = (
            f"💧 Hydration reminder!\n\n"
            f"You have a long day of meetings ahead. "
            f"Don't forget to stay hydrated!\n\n"
            f"Take a moment to grab some water. 💪"
        )
        
        try:
            reminder = ScheduledNotification.objects.create(
                tenant=self.tenant,
                notification_type=ScheduledNotification.NOTIFICATION_WELLNESS,
                scheduled_time=reminder_time,
                content=content,
                subject="💧 Hydration Reminder",
                channel=ScheduledNotification.CHANNEL_EMAIL,
            )
            return reminder
        except Exception as e:
            logger.error(f"Failed to schedule hydration reminder: {e}", exc_info=True)
            return None
    
    def _check_lunch_time(self, meetings: List[CalendarEvent]) -> ScheduledNotification | None:
        """Check if lunch time is blocked and schedule reminder."""
        try:
            from tenancy.models import TenantPreference
            prefs = TenantPreference.objects.get(tenant=self.tenant)
            
            if not prefs.lunch_time_start or not prefs.lunch_time_end:
                return None
            
            lunch_start = prefs.lunch_time_start
            lunch_end = prefs.lunch_time_end
            
            # Check if any meeting overlaps with lunch time
            # Lunch hours are wall-clock times in the tenant's timezone.
            tz = self.tenant.get_timezone()
            today = timezone.localtime(timezone.now(), tz).date()
            lunch_start_dt = tz.localize(datetime.combine(today, lunch_start))
            lunch_end_dt = tz.localize(datetime.combine(today, lunch_end))
            
            lunch_conflicts = [
                m for m in meetings
                if m.start_at < lunch_end_dt and m.end_at > lunch_start_dt
            ]
            
            if lunch_conflicts:
                # Schedule reminder before lunch time
                reminder_time = lunch_start_dt - timedelta(minutes=15)
                
                if reminder_time > timezone.now():
                    content = (
                        f"🍽️ Lunch reminder!\n\n"
                        f"You have meetings during your usual lunch time. "
                        f"Consider scheduling a break or having lunch earlier.\n\n"
                        f"Your usual lunch time: {lunch_start.strftime('%I:%M %p')} - {lunch_end.strftime('%I:%M %p')}"
                    )
                    
                    reminder = ScheduledNotification.objects.create(
                        tenant=self.tenant,
                        notification_type=ScheduledNotification.NOTIFICATION_WELLNESS,
                        scheduled_time=reminder_time,
                        content=content,
                        subject="🍽️ Lunch Reminder",
                        channel=ScheduledNotification.CHANNEL_EMAIL,
                    )
                    return reminder
        except Exception as e:
            logger.warning(f"Failed to check lunch time: {e}", exc_info=True)
        
        return None


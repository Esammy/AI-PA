"""
Notification Service - Phase 2: Smart Follow-ups & Reminders

Handles scheduling and sending of intelligent notifications.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from llm.factory import LLMProviderFactory
from tenancy.models import (
    CalendarEvent,
    ScheduledNotification,
    TenantPreference,
    Task,
    TenantUser,
)

logger = logging.getLogger(__name__)


class NotificationService:
    """Service for scheduling and sending intelligent notifications."""
    
    def __init__(self, tenant):
        self.tenant = tenant
        self.preferences = self._get_preferences()
    
    def _get_preferences(self) -> TenantPreference | None:
        """Get tenant preferences."""
        try:
            return TenantPreference.objects.get(tenant=self.tenant)
        except TenantPreference.DoesNotExist:
            # Create default preferences
            return TenantPreference.objects.create(
                tenant=self.tenant,
                reminder_lead_time=30
            )
    
    def schedule_meeting_reminders(self, event: CalendarEvent) -> ScheduledNotification | None:
        """
        Schedule reminders for a meeting.
        
        Args:
            event: CalendarEvent to schedule reminders for
        
        Returns:
            Created ScheduledNotification or None
        """
        if not self.preferences:
            logger.warning(f"No preferences found for tenant {self.tenant.id}")
            return None
        
        # Calculate reminder time
        reminder_time = event.start_at - timedelta(minutes=self.preferences.reminder_lead_time)
        
        # Don't schedule if reminder time is in the past
        if reminder_time <= timezone.now():
            logger.info(f"Reminder time {reminder_time} is in the past, skipping")
            return None
        
        # Generate context-aware reminder content
        reminder_content = self._generate_reminder_content(event)
        
        # Create notification
        notification = ScheduledNotification.objects.create(
            tenant=self.tenant,
            notification_type=ScheduledNotification.NOTIFICATION_MEETING_REMINDER,
            related_event=event,
            scheduled_time=reminder_time,
            content=reminder_content,
            subject=f"Reminder: {event.title}",
            channel=ScheduledNotification.CHANNEL_EMAIL,
        )
        
        logger.info(f"Scheduled reminder for event {event.id} at {reminder_time}")
        return notification
    
    def _generate_reminder_content(self, event: CalendarEvent) -> str:
        """Generate smart reminder with context."""
        content_parts = [
            f"Your meeting '{event.title}' starts in {self.preferences.reminder_lead_time} minutes.",
            f"📅 Time: {self._format_time_for_user(event.start_at)}",
        ]
        
        # Add Meet link if available
        meet_link = event.metadata.get('meet_link') if event.metadata else None
        if meet_link:
            content_parts.append(f"🎥 Join: {meet_link}")
        
        # Add context from previous meetings
        if hasattr(event, 'previous_meeting_id') and event.previous_meeting_id:
            try:
                prev_meeting = CalendarEvent.objects.get(id=event.previous_meeting_id)
                if prev_meeting.action_items:
                    pending = [
                        item for item in prev_meeting.action_items
                        if isinstance(item, dict) and item.get('status') != 'completed'
                    ]
                    if pending:
                        content_parts.append(f"\n📝 Pending from last time: {pending[0].get('task', 'N/A')}")
            except CalendarEvent.DoesNotExist:
                pass
        
        # Add prep notes if available
        if event.meeting_prep_notes:
            prep_preview = event.meeting_prep_notes[:200]
            if len(event.meeting_prep_notes) > 200:
                prep_preview += "..."
            content_parts.append(f"\n💡 Quick prep: {prep_preview}")
        
        return "\n".join(content_parts)
    
    def _format_time_for_user(self, dt: datetime) -> str:
        """Format datetime in user's timezone."""
        try:
            user_tz = self.tenant.get_timezone()
            local_dt = dt.astimezone(user_tz)
            return local_dt.strftime('%I:%M %p')
        except Exception:
            return dt.strftime('%I:%M %p')
    
    def send_due_notifications(self) -> Dict[str, Any]:
        """
        Send all due notifications.
        Should be called periodically (e.g., every minute via cron or Celery).
        
        Returns:
            Dict with stats about sent notifications
        """
        now = timezone.now()
        due_notifications = ScheduledNotification.objects.filter(
            tenant=self.tenant,
            scheduled_time__lte=now,
            sent=False
        )
        
        sent_count = 0
        failed_count = 0
        
        for notification in due_notifications:
            # Atomically claim the row before sending. The cron job, the
            # management command, the API and the Celery eta task can all
            # pick up the same unsent notification; without a claim each of
            # them sends it (sending includes a multi-second LLM call).
            claimed = ScheduledNotification.objects.filter(
                pk=notification.pk, sent=False,
            ).update(sent=True, sent_at=timezone.now())
            if not claimed:
                continue
            try:
                if notification.channel == ScheduledNotification.CHANNEL_EMAIL:
                    self._send_email_notification(notification)
                elif notification.channel == ScheduledNotification.CHANNEL_WHATSAPP:
                    self._send_whatsapp_notification(notification)
                sent_count += 1

            except Exception as e:
                logger.error(f"Failed to send notification {notification.id}: {e}", exc_info=True)
                # Release the claim so a later run can retry.
                ScheduledNotification.objects.filter(pk=notification.pk).update(sent=False, sent_at=None)
                failed_count += 1
        
        return {
            "sent": sent_count,
            "failed": failed_count,
            "total_checked": due_notifications.count()
        }
    
    def _send_email_notification(self, notification: ScheduledNotification):
        """Send notification via email."""
        recipient_email = self.tenant.primary_contact_email
        if not recipient_email:
            logger.warning(f"No email found for tenant {self.tenant.id}")
            return
        
        send_mail(
            subject=notification.subject or f"Notification: {notification.notification_type}",
            message=notification.content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient_email],
            fail_silently=False,
        )

    def _send_whatsapp_notification(self, notification: ScheduledNotification):
        """
        Send notification via WhatsApp. For task reminders: run Boss graph to get
        reminder text, send to tenant owner's phone, mark task reminder_sent.
        """
        if notification.notification_type == ScheduledNotification.NOTIFICATION_TASK_REMINDER:
            self._send_task_reminder_whatsapp(notification)
            return
        # Other WhatsApp notification types: use content as message body
        to_number = self._get_owner_whatsapp_number()
        if not to_number:
            logger.warning(f"No WhatsApp number for tenant {self.tenant.id}, skipping notification")
            return
        from services.notifications import WhatsAppService
        svc = WhatsAppService()
        result = svc.send_message(to_number=to_number, message=notification.content or notification.subject or "Notification")
        if not result.get("success"):
            raise RuntimeError(f"WhatsApp send failed: {result.get('error', 'unknown')}")

    def _get_owner_whatsapp_number(self) -> str | None:
        """Get tenant owner's WhatsApp number (E.164)."""
        owner = TenantUser.objects.filter(
            tenant=self.tenant,
            role=TenantUser.ROLE_OWNER,
            is_active=True,
        ).first()
        if not owner or not owner.phone_number or not owner.phone_number.strip():
            return None
        return owner.phone_number.strip()

    def _send_task_reminder_whatsapp(self, notification: ScheduledNotification):
        """Load task, run Boss graph for reminder text, send via WhatsApp, mark task.reminder_sent."""
        task_id = (notification.metadata or {}).get("task_id")
        if not task_id:
            logger.warning(f"Task reminder notification {notification.id} has no task_id in metadata")
            return
        try:
            task = Task.objects.for_tenant(self.tenant).get(id=task_id)
        except Task.DoesNotExist:
            logger.warning(f"Task {task_id} not found for reminder notification {notification.id}")
            return
        if task.status != Task.STATUS_SCHEDULED or task.reminder_sent:
            logger.info(f"Task {task_id} not scheduled or already reminded, skipping")
            return
        synthetic_message = (
            f"Remind the user: their scheduled task '{task.title}' is due now. Notes: {task.notes or 'None'}."
        )
        try:
            from agents.langgraph.graph import create_boss_chat_graph
            from agents.langgraph.state import initialize_state
            initial_state = initialize_state(
                user_message=synthetic_message,
                conversation_id=None,
                tenant=self.tenant,
            )
            graph = create_boss_chat_graph(self.tenant)
            final_state = graph.run(initial_state)
            response_text = (final_state.get("final_response") or "").strip()
            if not response_text:
                response_text = f"It's time for: {task.title}"
        except Exception as e:
            logger.error(f"Boss graph failed for task reminder: {e}", exc_info=True)
            response_text = f"It's time for: {task.title}"
        to_number = self._get_owner_whatsapp_number()
        if not to_number:
            logger.warning(f"No WhatsApp number for tenant {self.tenant.id}, sending task reminder via email fallback")
            notification.channel = ScheduledNotification.CHANNEL_EMAIL
            notification.content = response_text
            notification.subject = f"Task reminder: {task.title}"
            self._send_email_notification(notification)
        else:
            from services.notifications import WhatsAppService
            svc = WhatsAppService()
            result = svc.send_message(to_number=to_number, message=response_text)
            if not result.get("success"):
                # Raise so the notification stays unsent and is retried,
                # instead of being marked sent although nothing was delivered.
                raise RuntimeError(f"WhatsApp send failed for task reminder: {result.get('error', 'unknown')}")
        task.reminder_sent = True
        task.save(update_fields=["reminder_sent"])


class DailySummaryService:
    """Generate and send daily summaries."""
    
    def __init__(self, tenant):
        self.tenant = tenant
    
    def generate_daily_summary(self) -> str:
        """Generate morning summary of the day ahead."""
        # "Today" and day boundaries are in the tenant's timezone, not UTC.
        tz = self.tenant.get_timezone()
        today = timezone.localtime(timezone.now(), tz).date()
        tomorrow = today + timedelta(days=1)
        
        # Get today's meetings
        today_start = tz.localize(datetime.combine(today, datetime.min.time()))
        today_end = tz.localize(datetime.combine(today + timedelta(days=1), datetime.min.time()))
        
        today_meetings = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=today_start,
            start_at__lt=today_end,
            status=CalendarEvent.STATUS_SCHEDULED
        ).order_by('start_at')
        
        # Get tomorrow's first meeting
        tomorrow_start = tz.localize(datetime.combine(tomorrow, datetime.min.time()))
        tomorrow_end = tz.localize(datetime.combine(tomorrow + timedelta(days=1), datetime.min.time()))
        
        tomorrow_first = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=tomorrow_start,
            start_at__lt=tomorrow_end,
            status=CalendarEvent.STATUS_SCHEDULED
        ).order_by('start_at').first()
        
        # Generate summary with LLM
        summary_prompt = f"""Generate a friendly, concise daily summary for {self.tenant.name}.

Today's meetings ({today_meetings.count()}):
{self._format_meetings_for_prompt(today_meetings)}

Tomorrow's first meeting: {tomorrow_first.title if tomorrow_first else 'None scheduled'}

Create a warm, motivating summary that:
1. Highlights key meetings today
2. Mentions any prep needed
3. Notes any potential conflicts or busy periods
4. Ends with an encouraging note

Keep it under 150 words."""
        
        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=summary_prompt,
                tenant=self.tenant,
                system_prompt="You are a helpful executive assistant creating daily summaries. Be warm, concise, and motivating.",
                temperature=0.8
            )
            
            return response.content.strip()
        except Exception as e:
            logger.error(f"Failed to generate daily summary: {e}", exc_info=True)
            # Fallback to simple summary
            return self._generate_fallback_summary(today_meetings, tomorrow_first)
    
    def _format_meetings_for_prompt(self, meetings) -> str:
        """Format meetings for LLM prompt."""
        if not meetings:
            return "No meetings scheduled today."
        
        formatted = []
        for m in meetings:
            purpose = m.purpose[:50] if m.purpose else m.title[:50]
            time_str = m.start_at.strftime('%I:%M %p')
            formatted.append(f"- {time_str}: {m.title} ({purpose}...)")
        
        return "\n".join(formatted)
    
    def _generate_fallback_summary(self, today_meetings, tomorrow_first) -> str:
        """Generate a simple fallback summary without LLM."""
        summary_parts = [f"Good morning! Here's your day ahead:\n"]
        
        if today_meetings:
            summary_parts.append(f"You have {today_meetings.count()} meeting(s) today:")
            for m in today_meetings[:5]:  # Top 5
                time_str = m.start_at.strftime('%I:%M %p')
                summary_parts.append(f"  • {time_str}: {m.title}")
        else:
            summary_parts.append("You have a clear schedule today - great for focused work!")
        
        if tomorrow_first:
            summary_parts.append(f"\nTomorrow: {tomorrow_first.title} at {tomorrow_first.start_at.strftime('%I:%M %p')}")
        
        summary_parts.append("\nHave a productive day! 🚀")
        
        return "\n".join(summary_parts)
    
    def schedule_daily_summary(self, summary_time: datetime.time) -> ScheduledNotification:
        """
        Schedule a daily summary notification.
        
        Args:
            summary_time: Time of day to send summary (e.g., 8:00 AM)
        
        Returns:
            Created ScheduledNotification
        """
        # Calculate next occurrence
        # summary_time is a wall-clock time in the tenant's timezone.
        tz = self.tenant.get_timezone()
        now = timezone.now()
        today = timezone.localtime(now, tz).date()
        summary_datetime = tz.localize(datetime.combine(today, summary_time))
        
        # If time has passed today, schedule for tomorrow
        if summary_datetime <= now:
            summary_datetime = tz.localize(datetime.combine(today + timedelta(days=1), summary_time))
        
        summary_content = self.generate_daily_summary()
        
        notification = ScheduledNotification.objects.create(
            tenant=self.tenant,
            notification_type=ScheduledNotification.NOTIFICATION_DAILY_SUMMARY,
            scheduled_time=summary_datetime,
            content=summary_content,
            subject=f"Your day ahead - {summary_datetime.strftime('%A, %B %d')}",
            channel=ScheduledNotification.CHANNEL_EMAIL,
        )
        
        return notification


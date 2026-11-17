"""
Celery tasks for services app.
"""
import logging
from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task
def send_task_reminder_notification(notification_id):
    """
    Send a single task reminder at exact time (scheduled via eta).
    Loads ScheduledNotification, sends via NotificationService, marks notification sent.
    """
    from tenancy.models import ScheduledNotification
    from services.notification_service import NotificationService

    try:
        notification = ScheduledNotification.objects.get(id=notification_id)
    except ScheduledNotification.DoesNotExist:
        logger.info("Task reminder notification %s not found (may have been deleted)", notification_id)
        return
    if notification.sent:
        logger.debug("Task reminder notification %s already sent", notification_id)
        return
    if notification.notification_type != ScheduledNotification.NOTIFICATION_TASK_REMINDER:
        logger.warning("Notification %s is not a task reminder, skipping", notification_id)
        return
    tenant = notification.tenant
    svc = NotificationService(tenant)
    svc._send_task_reminder_whatsapp(notification)
    notification.sent = True
    notification.sent_at = timezone.now()
    notification.save(update_fields=['sent', 'sent_at'])

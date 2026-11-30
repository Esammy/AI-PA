"""
Task CRUD API for the Task Reminder System.
List, create, retrieve, update, delete tasks. Creates/updates ScheduledNotification for WhatsApp reminders.
"""
import logging
from datetime import datetime, timezone as dt_timezone

from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from core.authentication import SupabaseJWTAuthentication
from .mixins import TenantOwnerRequiredMixin
from .models import Task, TenantUser, ScheduledNotification

logger = logging.getLogger(__name__)


def _parse_iso_datetime(value):
    """
    Parse ISO 8601 datetime string into timezone-aware datetime.
    Accepts: 2025-02-22T19:30:00.000Z, 2025-02-22T19:30:00Z, 2025-02-22T19:30:00,
             2025-02-22T19:30 (treated as 19:30:00 in UTC if no offset).
    """
    if value is None:
        raise ValueError("scheduled_at is required")
    if not isinstance(value, str):
        value = str(value).strip()
    else:
        value = value.strip()
    if not value:
        raise ValueError("scheduled_at is required")
    # Normalize: replace Z with +00:00 for fromisoformat
    if value.upper().endswith("Z"):
        value = value[:-1] + "+00:00"
    # If no timezone and no seconds, add :00 so we have HH:MM:00
    if "T" in value and value.count(":") == 1:
        value = value + ":00"
    try:
        dt = datetime.fromisoformat(value)
    except ValueError as e:
        logger.warning("scheduled_at parse failed: value=%r error=%s", value, e)
        raise
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, dt_timezone.utc)
    return dt


def _parse_from_to_datetime(value):
    """
    Parse ISO datetime string for from/to query params into timezone-aware datetime.
    Returns aware datetime (as-is if already aware, else made aware in UTC), or None on failure.
    """
    if not value or not isinstance(value, str):
        return None
    value = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        logger.debug("from/to date parse failed: value=%r", value)
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, dt_timezone.utc)
    return dt


def _get_tenant_from_request(request):
    """Get tenant from request (set by middleware or tenant_user)."""
    tenant = getattr(request, "tenant", None)
    if not tenant:
        tenant_user = getattr(request, "tenant_user", None)
        if tenant_user:
            tenant = tenant_user.tenant
    return tenant


def _schedule_task_reminder_notification(task: Task) -> ScheduledNotification | None:
    """
    Create or update a ScheduledNotification for this task (WhatsApp at scheduled_at).
    Only schedules if task is scheduled and scheduled_at is in the future.
    """
    if task.status != Task.STATUS_SCHEDULED:
        return None
    if task.scheduled_at <= timezone.now():
        return None
    # One notification per task: lookup by metadata task_id or create
    existing = ScheduledNotification.objects.filter(
        tenant=task.tenant,
        notification_type=ScheduledNotification.NOTIFICATION_TASK_REMINDER,
        sent=False,
        metadata__task_id=str(task.id),
    ).first()
    defaults = {
        "scheduled_time": task.scheduled_at,
        "content": task.title,
        "subject": f"Task: {task.title}",
        "channel": ScheduledNotification.CHANNEL_WHATSAPP,
        "metadata": {"task_id": str(task.id)},
    }
    if existing:
        for key, value in defaults.items():
            setattr(existing, key, value)
        existing.save()
        return existing
    return ScheduledNotification.objects.create(
        tenant=task.tenant,
        notification_type=ScheduledNotification.NOTIFICATION_TASK_REMINDER,
        **defaults,
    )


def _delete_task_reminder_notification(task: Task) -> None:
    """Remove any unsent ScheduledNotification for this task."""
    ScheduledNotification.objects.filter(
        tenant=task.tenant,
        notification_type=ScheduledNotification.NOTIFICATION_TASK_REMINDER,
        sent=False,
        metadata__task_id=str(task.id),
    ).delete()


def _enqueue_task_reminder_celery(notification: ScheduledNotification, scheduled_at) -> None:
    """Enqueue Celery task to send this reminder at scheduled_at. Log and continue if Celery unavailable."""
    try:
        from services.tasks import send_task_reminder_notification
        send_task_reminder_notification.apply_async(
            args=[str(notification.id)],
            eta=scheduled_at,
        )
        logger.info("Enqueued Celery task for task reminder at %s (notification %s)", scheduled_at, notification.id)
    except Exception as e:
        logger.warning(
            "Could not enqueue Celery task for task reminder: %s (%s). Start Celery worker and ensure Redis is running. Backup: python manage.py send_due_notifications",
            e.__class__.__name__,
            e,
        )


class TaskListCreateView(TenantOwnerRequiredMixin, APIView):
    """GET: list tasks (optional query: date, status, from, to). POST: create task."""
    permission_classes = [IsAuthenticated]
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]

    def get(self, request):
        tenant = _get_tenant_from_request(request)
        if not tenant:
            return Response({"error": "Tenant not found"}, status=status.HTTP_404_NOT_FOUND)
        qs = Task.objects.for_tenant(tenant)
        date = request.query_params.get("date")
        status_filter = request.query_params.get("status")
        from_date = request.query_params.get("from")
        to_date = request.query_params.get("to")
        reminder_sent_param = request.query_params.get("reminder_sent")
        upcoming_mode = request.query_params.get("upcoming", "").lower() in ("1", "true", "yes")
        try:
            page = max(1, int(request.query_params.get("page", 1)))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(request.query_params.get("page_size", 6))))
        except (TypeError, ValueError):
            page_size = 6
        if upcoming_mode:
            qs = qs.filter(
                scheduled_at__gte=timezone.now(),
                status=Task.STATUS_SCHEDULED,
                reminder_sent=False,
            )
        if date and not upcoming_mode:
            try:
                d = datetime.strptime(date, "%Y-%m-%d").date()
                start = timezone.make_aware(datetime.combine(d, datetime.min.time()))
                end = timezone.make_aware(datetime.combine(d, datetime.max.time()))
                qs = qs.filter(scheduled_at__gte=start, scheduled_at__lte=end)
            except ValueError:
                pass
        if status_filter and not upcoming_mode:
            qs = qs.filter(status=status_filter)
        if reminder_sent_param is not None and reminder_sent_param != "" and not upcoming_mode:
            if str(reminder_sent_param).lower() in ("true", "1", "yes"):
                qs = qs.filter(reminder_sent=True)
            elif str(reminder_sent_param).lower() in ("false", "0", "no"):
                qs = qs.filter(reminder_sent=False)
        if from_date and not upcoming_mode:
            start = _parse_from_to_datetime(from_date)
            if start is not None:
                qs = qs.filter(scheduled_at__gte=start)
        if to_date:
            end = _parse_from_to_datetime(to_date)
            if end is not None:
                qs = qs.filter(scheduled_at__lte=end)
        qs = qs.order_by("-scheduled_at")
        count = qs.count()
        start = (page - 1) * page_size
        page_qs = qs[start : start + page_size]
        data = [
            {
                "id": str(t.id),
                "title": t.title,
                "scheduled_at": t.scheduled_at.isoformat(),
                "notes": t.notes,
                "status": t.status,
                "reminder_sent": t.reminder_sent,
                "created_at": t.created_at.isoformat(),
                "updated_at": t.updated_at.isoformat(),
            }
            for t in page_qs
        ]
        return Response(
            {
                "count": count,
                "page": page,
                "page_size": page_size,
                "results": data,
            }
        )

    def post(self, request):
        tenant = _get_tenant_from_request(request)
        if not tenant:
            return Response({"error": "Tenant not found"}, status=status.HTTP_404_NOT_FOUND)
        title = request.data.get("title")
        scheduled_at_raw = request.data.get("scheduled_at")
        notes = request.data.get("notes") or ""
        status_val = request.data.get("status", Task.STATUS_SCHEDULED)
        if not title:
            return Response(
                {"error": "title is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            scheduled_at = _parse_iso_datetime(scheduled_at_raw)
        except (ValueError, TypeError, AttributeError) as e:
            return Response(
                {"error": str(e) if isinstance(e, ValueError) else "scheduled_at must be ISO 8601 datetime"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if status_val not in [Task.STATUS_SCHEDULED, Task.STATUS_COMPLETED, Task.STATUS_CANCELLED]:
            status_val = Task.STATUS_SCHEDULED
        task = Task.objects.create(
            tenant=tenant,
            title=title.strip(),
            scheduled_at=scheduled_at,
            notes=notes.strip(),
            status=status_val,
        )
        if task.status == Task.STATUS_SCHEDULED and task.scheduled_at > timezone.now():
            notification = _schedule_task_reminder_notification(task)
            if notification:
                _enqueue_task_reminder_celery(notification, task.scheduled_at)
        return Response(
            {
                "id": str(task.id),
                "title": task.title,
                "scheduled_at": task.scheduled_at.isoformat(),
                "notes": task.notes,
                "status": task.status,
                "reminder_sent": task.reminder_sent,
                "created_at": task.created_at.isoformat(),
                "updated_at": task.updated_at.isoformat(),
            },
            status=status.HTTP_201_CREATED,
        )


class TaskDetailView(TenantOwnerRequiredMixin, APIView):
    """GET: retrieve one task. PATCH: update. DELETE: delete."""
    permission_classes = [IsAuthenticated]
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]

    def _get_task(self, request, pk):
        tenant = _get_tenant_from_request(request)
        if not tenant:
            return None, Response({"error": "Tenant not found"}, status.HTTP_404_NOT_FOUND)
        try:
            task = Task.objects.for_tenant(tenant).get(id=pk)
            return task, None
        except Task.DoesNotExist:
            return None, Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)

    def _serialize(self, task):
        return {
            "id": str(task.id),
            "title": task.title,
            "scheduled_at": task.scheduled_at.isoformat(),
            "notes": task.notes,
            "status": task.status,
            "reminder_sent": task.reminder_sent,
            "created_at": task.created_at.isoformat(),
            "updated_at": task.updated_at.isoformat(),
        }

    def get(self, request, pk):
        task, err = self._get_task(request, pk)
        if err:
            return err
        return Response(self._serialize(task))

    def patch(self, request, pk):
        task, err = self._get_task(request, pk)
        if err:
            return err
        if "title" in request.data and request.data["title"] is not None:
            task.title = str(request.data["title"]).strip()
        if "notes" in request.data:
            task.notes = (request.data["notes"] or "").strip()
        if "status" in request.data and request.data["status"] in [
            Task.STATUS_SCHEDULED,
            Task.STATUS_COMPLETED,
            Task.STATUS_CANCELLED,
        ]:
            task.status = request.data["status"]
        if "scheduled_at" in request.data:
            try:
                task.scheduled_at = _parse_iso_datetime(request.data["scheduled_at"])
            except (ValueError, TypeError, AttributeError):
                pass
        task.save()
        _delete_task_reminder_notification(task)
        if task.status == Task.STATUS_SCHEDULED and task.scheduled_at > timezone.now():
            notification = _schedule_task_reminder_notification(task)
            if notification:
                _enqueue_task_reminder_celery(notification, task.scheduled_at)
        return Response(self._serialize(task))

    def delete(self, request, pk):
        task, err = self._get_task(request, pk)
        if err:
            return err
        _delete_task_reminder_notification(task)
        task.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

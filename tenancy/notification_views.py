"""
In-app notification center API.
Returns recent sent ScheduledNotifications for the tenant and unread count;
supports marking all as read via TenantUser.last_notifications_seen_at.
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.authentication import SupabaseJWTAuthentication
from .mixins import TenantOwnerRequiredMixin
from .models import ScheduledNotification, TenantUser

# Map notification_type to frontend path for "View" link
NOTIFICATION_TYPE_LINKS = {
    ScheduledNotification.NOTIFICATION_TASK_REMINDER: "/app/tasks",
    ScheduledNotification.NOTIFICATION_MEETING_REMINDER: "/app/meetings",
    ScheduledNotification.NOTIFICATION_DAILY_SUMMARY: "/app/dashboard",
    ScheduledNotification.NOTIFICATION_FOLLOW_UP: "/app/dashboard",
    ScheduledNotification.NOTIFICATION_WELLNESS: "/app/dashboard",
    ScheduledNotification.NOTIFICATION_FOCUS_TIME: "/app/dashboard",
}

LIST_DAYS = 7
LIST_LIMIT = 50


def _get_tenant_from_request(request):
    """Get tenant from request (set by middleware or tenant_user)."""
    tenant = getattr(request, "tenant", None)
    if not tenant:
        tenant_user = getattr(request, "tenant_user", None)
        if tenant_user:
            tenant = tenant_user.tenant
    return tenant


class NotificationListView(TenantOwnerRequiredMixin, APIView):
    """GET /api/v1/notifications/ - List recent notifications and unread count."""
    permission_classes = [IsAuthenticated]
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN, TenantUser.ROLE_MEMBER]

    def get(self, request):
        tenant = _get_tenant_from_request(request)
        if not tenant:
            return Response({"error": "Tenant not found"}, status=status.HTTP_404_NOT_FOUND)
        tenant_user = getattr(request, "tenant_user", None)
        if not tenant_user:
            return Response({"error": "Not authorized"}, status=status.HTTP_403_FORBIDDEN)

        since = timezone.now() - timedelta(days=LIST_DAYS)
        qs = (
            ScheduledNotification.objects.for_tenant(tenant)
            .filter(sent=True, sent_at__isnull=False, sent_at__gte=since)
            .order_by("-sent_at")[:LIST_LIMIT]
        )
        items = []
        for n in qs:
            body = (n.content or "")[:100]
            if len(n.content or "") > 100:
                body = body + "..."
            items.append({
                "id": str(n.id),
                "type": n.notification_type,
                "title": n.subject or ("Task Reminder" if n.notification_type == ScheduledNotification.NOTIFICATION_TASK_REMINDER else n.get_notification_type_display()),
                "body": body,
                "sent_at": n.sent_at.isoformat() if n.sent_at else None,
                "link": NOTIFICATION_TYPE_LINKS.get(n.notification_type, ""),
            })

        seen_at = getattr(tenant_user, "last_notifications_seen_at", None)
        if seen_at is None:
            unread_count = len(items)
        else:
            unread_count = (
                ScheduledNotification.objects.for_tenant(tenant)
                .filter(sent=True, sent_at__isnull=False, sent_at__gt=seen_at)
                .count()
            )

        return Response({"items": items, "unread_count": unread_count})


class NotificationMarkSeenView(TenantOwnerRequiredMixin, APIView):
    """POST /api/v1/notifications/seen/ - Mark all notifications as read."""
    permission_classes = [IsAuthenticated]
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN, TenantUser.ROLE_MEMBER]

    def post(self, request):
        tenant_user = getattr(request, "tenant_user", None)
        if not tenant_user:
            return Response({"error": "Not authorized"}, status=status.HTTP_403_FORBIDDEN)
        tenant_user.last_notifications_seen_at = timezone.now()
        tenant_user.save(update_fields=["last_notifications_seen_at"])
        return Response({"ok": True})

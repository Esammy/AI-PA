"""
Management command to send all due notifications for every tenant.
Run periodically (e.g. every 1-5 minutes via cron or Celery) to process
task reminders, meeting reminders, and other scheduled notifications.

Usage:
    python manage.py send_due_notifications
"""
from django.core.management.base import BaseCommand
from tenancy.models import Tenant
from services.notification_service import NotificationService


class Command(BaseCommand):
    help = "Send due notifications for all active tenants (task reminders, meeting reminders, etc.)"

    def handle(self, *args, **options):
        tenants = Tenant.objects.filter(is_active=True)
        total_sent = 0
        total_failed = 0
        for tenant in tenants:
            try:
                svc = NotificationService(tenant)
                result = svc.send_due_notifications()
                sent = result.get("sent", 0)
                failed = result.get("failed", 0)
                total_sent += sent
                total_failed += failed
                if sent or failed:
                    self.stdout.write(
                        f"Tenant {tenant.slug}: sent={sent}, failed={failed}"
                    )
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f"Tenant {tenant.slug}: error - {e}")
                )
                total_failed += 1
        self.stdout.write(
            self.style.SUCCESS(f"Done. Total sent={total_sent}, failed={total_failed}")
        )

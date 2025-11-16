# Generated migration to add timezone field to Tenant model

from django.db import migrations, models
import logging

logger = logging.getLogger(__name__)


def migrate_existing_tenants_to_africa_lagos(apps, schema_editor):
    """
    Migrate existing tenants to Africa/Lagos timezone (current default).
    
    This preserves the current behavior for existing tenants.
    New tenants will default to UTC.
    """
    Tenant = apps.get_model('tenancy', 'Tenant')
    updated = Tenant.objects.update(timezone='Africa/Lagos')
    logger.info(f"Migrated {updated} existing tenants to Africa/Lagos timezone")


def reverse_migration(apps, schema_editor):
    """
    Reverse migration - set all timezones to UTC.
    """
    Tenant = apps.get_model('tenancy', 'Tenant')
    Tenant.objects.update(timezone='UTC')
    logger.info("Reversed timezone migration - set all to UTC")


class Migration(migrations.Migration):

    dependencies = [
        ('tenancy', '0005_alter_serviceconnection_access_token_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='tenant',
            name='timezone',
            field=models.CharField(
                default='UTC',
                help_text="IANA timezone identifier (e.g., 'America/New_York', 'Africa/Lagos', 'UTC')",
                max_length=64
            ),
        ),
        migrations.RunPython(
            migrate_existing_tenants_to_africa_lagos,
            reverse_code=reverse_migration,
        ),
    ]


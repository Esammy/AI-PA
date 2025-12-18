# Generated migration for performance indexes
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tenancy', '0017_add_django_user_to_tenantuser'),
    ]

    operations = [
        # TenantUser indexes
        migrations.AddIndex(
            model_name='tenantuser',
            index=models.Index(fields=['tenant', 'role'], name='tenant_users_tenant_role_idx'),
        ),
        migrations.AddIndex(
            model_name='tenantuser',
            index=models.Index(fields=['tenant', 'is_active'], name='tenant_users_tenant_active_idx'),
        ),
        migrations.AddIndex(
            model_name='tenantuser',
            index=models.Index(fields=['email'], name='tenant_users_email_idx'),
        ),
        
        # Conversation indexes
        migrations.AddIndex(
            model_name='conversation',
            index=models.Index(fields=['tenant', 'contact', 'occurred_at'], name='conversations_tenant_contact_time_idx'),
        ),
        migrations.AddIndex(
            model_name='conversation',
            index=models.Index(fields=['tenant', 'channel', 'occurred_at'], name='conversations_tenant_channel_time_idx'),
        ),
        
        # Contact indexes
        migrations.AddIndex(
            model_name='contact',
            index=models.Index(fields=['tenant', 'last_interacted_at'], name='contacts_tenant_last_interact_idx'),
        ),
        migrations.AddIndex(
            model_name='contact',
            index=models.Index(fields=['tenant', 'relationship_strength'], name='contacts_tenant_relationship_idx'),
        ),
        
        # CalendarEvent indexes
        migrations.AddIndex(
            model_name='calendarevent',
            index=models.Index(fields=['tenant', 'status', 'start_at'], name='calendar_events_tenant_status_time_idx'),
        ),
        migrations.AddIndex(
            model_name='calendarevent',
            index=models.Index(fields=['tenant', 'organizer_email', 'start_at'], name='calendar_events_tenant_org_time_idx'),
        ),
        
        # AgentExecution indexes (for performance monitoring)
        migrations.AddIndex(
            model_name='agentexecution',
            index=models.Index(fields=['tenant', 'created_at'], name='agent_exec_tenant_created_idx'),
        ),
        migrations.AddIndex(
            model_name='agentexecution',
            index=models.Index(fields=['tenant', 'agent_type', 'status'], name='agent_exec_tenant_type_status_idx'),
        ),
        
        # LLMUsage indexes (for cost tracking)
        migrations.AddIndex(
            model_name='llmusage',
            index=models.Index(fields=['tenant', 'provider', 'occurred_at'], name='llm_usage_tenant_provider_time_idx'),
        ),
        
        # ServiceConnection indexes
        migrations.AddIndex(
            model_name='serviceconnection',
            index=models.Index(fields=['tenant', 'service_type', 'is_active'], name='service_conn_tenant_type_active_idx'),
        ),
    ]

# Generated manually for Task Reminder System

import uuid
from django.db import migrations, models
import django.db.models.deletion
from django.utils import timezone


class Migration(migrations.Migration):

    dependencies = [
        ('tenancy', '0023_add_phone_number_to_tenantuser'),
    ]

    operations = [
        migrations.CreateModel(
            name='Task',
            fields=[
                ('created_at', models.DateTimeField(default=timezone.now, editable=False)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('title', models.CharField(max_length=255)),
                ('scheduled_at', models.DateTimeField(help_text='When the task is due (UTC)')),
                ('notes', models.TextField(blank=True)),
                ('status', models.CharField(
                    choices=[('scheduled', 'Scheduled'), ('completed', 'Completed'), ('cancelled', 'Cancelled')],
                    default='scheduled',
                    max_length=20,
                )),
                ('reminder_sent', models.BooleanField(default=False)),
                ('tenant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='tasks', to='tenancy.tenant')),
            ],
            options={
                'db_table': 'tenancy_task',
                'ordering': ['scheduled_at'],
            },
        ),
        migrations.AddIndex(
            model_name='task',
            index=models.Index(fields=['tenant', 'scheduled_at'], name='tenancy_task_tenant_sched_idx'),
        ),
        migrations.AddIndex(
            model_name='task',
            index=models.Index(fields=['tenant', 'status'], name='tenancy_task_tenant_status_idx'),
        ),
    ]

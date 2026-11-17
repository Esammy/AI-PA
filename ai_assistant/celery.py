"""
Celery app for ai_assistant project.
Uses Django settings with CELERY_ namespace; autodiscovers tasks from installed apps.
"""
import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ai_assistant.settings')
app = Celery('ai_assistant')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()

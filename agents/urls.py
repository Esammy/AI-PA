"""
URL configuration for agents app.
"""
from django.urls import path

from .views import ChatView, OrchestratorStatusView, OrchestratorTriggerView

app_name = 'agents'

urlpatterns = [
    path('chat/', ChatView.as_view(), name='chat'),
    path('trigger/', OrchestratorTriggerView.as_view(), name='orchestrator-trigger'),
    path('status/', OrchestratorStatusView.as_view(), name='orchestrator-status'),
]


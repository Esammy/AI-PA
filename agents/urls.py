"""
URL configuration for agents app.
"""
from django.urls import path

from .views import OrchestratorStatusView, PublicChatView, BossChatView

app_name = 'agents'

urlpatterns = [
    path('chat/public/', PublicChatView.as_view(), name='chat-public'),
    path('chat/boss/', BossChatView.as_view(), name='chat-boss'),
    path('status/', OrchestratorStatusView.as_view(), name='orchestrator-status'),
]


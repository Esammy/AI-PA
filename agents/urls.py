"""
URL configuration for agents app.
"""
from django.urls import path

from .views import ChatView, OrchestratorStatusView, OrchestratorTriggerView, PublicChatView, BossChatView

app_name = 'agents'

urlpatterns = [
    path('chat/', ChatView.as_view(), name='chat'),
    path('chat/public/', PublicChatView.as_view(), name='chat-public'),
    path('chat/boss/', BossChatView.as_view(), name='chat-boss'),
    path('trigger/', OrchestratorTriggerView.as_view(), name='orchestrator-trigger'),
    path('status/', OrchestratorStatusView.as_view(), name='orchestrator-status'),
]


"""
Dashboard URL Configuration
"""
from django.urls import path
from .views import (
    DashboardStatsView,
    DashboardActivityView,
    ConversationHistoryView,
    ConversationDetailView,
)

urlpatterns = [
    path('stats/', DashboardStatsView.as_view(), name='dashboard-stats'),
    path('activity/', DashboardActivityView.as_view(), name='dashboard-activity'),
    path('conversations/', ConversationHistoryView.as_view(), name='conversation-history'),
    path('conversations/<uuid:conversation_id>/', ConversationDetailView.as_view(), name='conversation-detail'),
]

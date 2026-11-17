"""
URL configuration for tenancy app - Agent Configuration and Tenant Pages.
"""
from django.urls import path

from .views import (
    AgentConfigUpdateView,
    AgentConfigView,
    agent_config_preview,
    tenant_timezone,
    AgentConfigByRoleView,
    CapabilityPolicyView,
    PublicBookingPageView,
    BossChatPageView,
    DashboardView,
    SlugAvailabilityView,
)
from .task_views import TaskListCreateView, TaskDetailView
from .notification_views import NotificationListView, NotificationMarkSeenView

app_name = 'tenancy'

# Main site API URLs (used on www.yourplatform.com)
urlpatterns = [
    path('agent-config/', AgentConfigView.as_view(), name='agent-config'),
    path('agent-config/update/', AgentConfigUpdateView.as_view(), name='agent-config-update'),
    path('agent-config/<str:agent_role>/', AgentConfigByRoleView.as_view(), name='agent-config-by-role'),
    path('agents/policy/<str:agent_role>/', CapabilityPolicyView.as_view(), name='capability-policy'),
    path('agent-config/preview/', agent_config_preview, name='agent-config-preview'),
    path('timezone/', tenant_timezone, name='tenant-timezone'),
    path('check-slug/', SlugAvailabilityView.as_view(), name='check-slug'),
    # Phase 6: Dashboard
    path('dashboard/', DashboardView.as_view(), name='dashboard'),
    # Task Reminder System
    path('tasks/', TaskListCreateView.as_view(), name='task-list-create'),
    path('tasks/<uuid:pk>/', TaskDetailView.as_view(), name='task-detail'),
    # In-app notification center
    path('notifications/', NotificationListView.as_view(), name='notification-list'),
    path('notifications/seen/', NotificationMarkSeenView.as_view(), name='notification-mark-seen'),
]

# ============================================================================
# Phase 2: Tenant Subdomain URLs
# These URLs are only active on tenant subdomains (e.g., johndoe.yourplatform.com)
# They are included conditionally in the main urls.py based on request.tenant
# ============================================================================

tenant_urlpatterns = [
    # Public booking page (root of tenant subdomain)
    path('', PublicBookingPageView.as_view(), name='booking-page'),
    
    # Boss chat page
    path('boss/', BossChatPageView.as_view(), name='boss-chat-page'),
    
    # API endpoints (re-route existing chat endpoints to shorter paths)
    # Note: These will be included from agents.urls in main urls.py
    # We define them here for clarity, but they're actually handled by agents.urls
]


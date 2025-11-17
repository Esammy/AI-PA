"""
URL configuration for tenancy app - Agent Configuration.
"""
from django.urls import path

from .views import (
    AgentConfigUpdateView,
    AgentConfigView,
    agent_config_preview,
    tenant_timezone,
    AgentConfigByRoleView,
    CapabilityPolicyView,
)

app_name = 'tenancy'

urlpatterns = [
    path('agent-config/', AgentConfigView.as_view(), name='agent-config'),
    path('agent-config/update/', AgentConfigUpdateView.as_view(), name='agent-config-update'),
    path('agent-config/<str:agent_role>/', AgentConfigByRoleView.as_view(), name='agent-config-by-role'),
    path('agents/policy/<str:agent_role>/', CapabilityPolicyView.as_view(), name='capability-policy'),
    path('agent-config/preview/', agent_config_preview, name='agent-config-preview'),
    path('timezone/', tenant_timezone, name='tenant-timezone'),
]


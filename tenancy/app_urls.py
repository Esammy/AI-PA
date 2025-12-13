"""
App URL patterns for /app/* routes
New authenticated app shell routes following UI/UX specification.
"""
from django.urls import path

from .app_views import (
    AppDashboardView,
    AppChatView,
    AppMeetingsView,
    AppSettingsBaseView,
    AppSettingsProfileView,
    AppSettingsAssistantView,
    AppSettingsIntegrationsView,
    AppSettingsLinksView,
)

app_name = 'app'

urlpatterns = [
    # Main app routes
    path('dashboard/', AppDashboardView.as_view(), name='dashboard'),
    path('chat/', AppChatView.as_view(), name='chat'),
    path('meetings/', AppMeetingsView.as_view(), name='meetings'),
    
    # Settings routes
    path('settings/', AppSettingsBaseView.as_view(), name='settings-base'),
    path('settings/profile/', AppSettingsProfileView.as_view(), name='settings-profile'),
    path('settings/assistant/', AppSettingsAssistantView.as_view(), name='settings-assistant'),
    path('settings/integrations/', AppSettingsIntegrationsView.as_view(), name='settings-integrations'),
    path('settings/links/', AppSettingsLinksView.as_view(), name='settings-links'),
]


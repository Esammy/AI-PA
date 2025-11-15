"""
URL configuration for services app - OAuth connections.
"""
from django.urls import path

from .views import (
    GoogleCalendarConnectView,
    ServiceDisconnectView,
    ServiceStatusView,
    google_calendar_callback,
    oauth_config_check,
)

app_name = 'services'

urlpatterns = [
    path('status/', ServiceStatusView.as_view(), name='service-status'),
    path('calendar/google/connect/', GoogleCalendarConnectView.as_view(), name='google-calendar-connect'),
    path('calendar/google/callback/', google_calendar_callback, name='google-calendar-callback'),
    path('disconnect/', ServiceDisconnectView.as_view(), name='service-disconnect'),
    path('oauth-config-check/', oauth_config_check, name='oauth-config-check'),
]


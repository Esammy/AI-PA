"""
URL configuration for services app - OAuth connections.
"""
from django.urls import path

from .views import (
    CalendarEventsView,
    GoogleCalendarConnectView,
    OutlookCalendarConnectView,
    ServiceDisconnectView,
    ServiceStatusView,
    auto_block_focus_time,
    google_calendar_callback,
    learn_preferences_from_history,
    oauth_config_check,
    outlook_calendar_callback,
    preference_suggestions,
    preferences_view,
    schedule_daily_summary,
    schedule_wellness_reminders,
    send_due_notifications,
    suggest_optimal_times,
)
from .whatsapp_webhook import whatsapp_webhook

app_name = 'services'

urlpatterns = [
    path('status/', ServiceStatusView.as_view(), name='service-status'),
    path('calendar/events/', CalendarEventsView.as_view(), name='calendar-events'),
    path('calendar/google/connect/', GoogleCalendarConnectView.as_view(), name='google-calendar-connect'),
    path('calendar/google/callback/', google_calendar_callback, name='google-calendar-callback'),
    path('calendar/outlook/connect/', OutlookCalendarConnectView.as_view(), name='outlook-calendar-connect'),
    path('calendar/outlook/callback/', outlook_calendar_callback, name='outlook-calendar-callback'),
    path('disconnect/', ServiceDisconnectView.as_view(), name='service-disconnect'),
    path('oauth-config-check/', oauth_config_check, name='oauth-config-check'),
    # Phase 1: Preferences endpoints
    path('preferences/', preferences_view, name='preferences'),
    path('preferences/learn-from-history/', learn_preferences_from_history, name='learn-preferences'),
    path('preferences/suggestions/', preference_suggestions, name='preference-suggestions'),
    # Phase 2: Proactive Intelligence endpoints
    path('notifications/send-due/', send_due_notifications, name='send-due-notifications'),
    path('notifications/daily-summary/', schedule_daily_summary, name='schedule-daily-summary'),
    path('focus-time/auto-block/', auto_block_focus_time, name='auto-block-focus-time'),
    path('optimal-times/', suggest_optimal_times, name='suggest-optimal-times'),
    path('wellness/reminders/', schedule_wellness_reminders, name='schedule-wellness-reminders'),
    # WhatsApp webhook
    path('whatsapp/webhook/', whatsapp_webhook, name='whatsapp-webhook'),
]
"""
WebSocket URL routing for meeting transcription.
"""
from django.urls import re_path
from .consumers import MeetingTranscriptionConsumer

websocket_urlpatterns = [
    re_path(r'ws/meetings/realtime/$', MeetingTranscriptionConsumer.as_asgi()),
    re_path(r'ws/meetings/transcribe/$', MeetingTranscriptionConsumer.as_asgi()),  # Alternative path
    re_path(r'ws/meeting/$', MeetingTranscriptionConsumer.as_asgi()),  # Keep for backward compatibility
]


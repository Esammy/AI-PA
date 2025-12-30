"""
WebSocket URL routing for boss chat streaming.
"""
from django.urls import re_path
from .consumers import BossChatStreamingConsumer

websocket_urlpatterns = [
    re_path(r'ws/boss-chat/$', BossChatStreamingConsumer.as_asgi()),
]


"""
URL configuration for LLM app.
"""
from django.urls import path

from .views import LLMProvidersStatusView, LLMTestView

app_name = 'llm'

urlpatterns = [
    path('test/', LLMTestView.as_view(), name='llm-test'),
    path('providers/', LLMProvidersStatusView.as_view(), name='llm-providers-status'),
]


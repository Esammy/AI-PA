"""
URL configuration for meeting_minutes app.
"""
from django.urls import path

from .views import (
    StartRecordingView,
    StopRecordingView,
    RecordingStatusView,
    UploadAudioView,
    MinutesListView,
    DownloadTranscriptionView,
    DownloadMinutesView,
)

app_name = 'meeting_minutes'

urlpatterns = [
    path('recordings/start/', StartRecordingView.as_view(), name='start-recording'),
    path('recordings/stop/', StopRecordingView.as_view(), name='stop-recording'),
    path('recordings/status/', RecordingStatusView.as_view(), name='recording-status'),
    path('recordings/<uuid:recording_id>/upload/', UploadAudioView.as_view(), name='upload-audio'),
    path('minutes/', MinutesListView.as_view(), name='minutes-list'),
    path(
        'minutes/<uuid:recording_id>/transcription/',
        DownloadTranscriptionView.as_view(),
        name='download-transcription'
    ),
    path(
        'minutes/<uuid:minutes_id>/download/',
        DownloadMinutesView.as_view(),
        name='download-minutes'
    ),
]


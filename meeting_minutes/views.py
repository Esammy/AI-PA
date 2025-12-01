"""
API Views for Meeting Minutes.
"""
from __future__ import annotations

import logging
from typing import Any

from django.http import HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.authentication import SupabaseJWTAuthentication
from meeting_minutes.models import MeetingMinutes, MeetingRecording
from meeting_minutes.services.recording_service import RecordingService
from tenancy.mixins import TenantOwnerRequiredMixin

logger = logging.getLogger(__name__)


class StartRecordingView(TenantOwnerRequiredMixin, APIView):
    """Start recording session."""
    
    authentication_classes = [SupabaseJWTAuthentication]
    permission_classes = []
    
    def post(self, request):
        """Start a new recording session."""
        calendar_event_id = request.data.get('calendar_event_id')
        
        service = RecordingService(request.tenant)
        result = service.start_recording(
            calendar_event_id=calendar_event_id,
            started_by="user"
        )
        
        if result.get("success"):
            return Response(result, status=status.HTTP_201_CREATED)
        else:
            return Response(result, status=status.HTTP_400_BAD_REQUEST)


class StopRecordingView(TenantOwnerRequiredMixin, APIView):
    """Stop recording session."""
    
    authentication_classes = [SupabaseJWTAuthentication]
    permission_classes = []
    
    def post(self, request):
        """Stop an active recording session."""
        recording_id = request.data.get('recording_id')
        
        service = RecordingService(request.tenant)
        result = service.stop_recording(recording_id=recording_id)
        
        if result.get("success"):
            return Response(result, status=status.HTTP_200_OK)
        else:
            return Response(result, status=status.HTTP_400_BAD_REQUEST)


class RecordingStatusView(TenantOwnerRequiredMixin, APIView):
    """Get recording and processing status."""
    
    authentication_classes = [SupabaseJWTAuthentication]
    permission_classes = []
    
    def get(self, request):
        """Get recording status."""
        recording_id = request.query_params.get('recording_id')
        
        service = RecordingService(request.tenant)
        result = service.get_status(recording_id=recording_id)
        
        return Response(result, status=status.HTTP_200_OK)


class UploadAudioView(TenantOwnerRequiredMixin, APIView):
    """Upload audio chunks (for streaming upload)."""
    
    authentication_classes = [SupabaseJWTAuthentication]
    permission_classes = []
    
    def post(self, request):
        """Upload audio chunk."""
        recording_id = request.data.get('recording_id')
        audio_file = request.FILES.get('audio')
        chunk_number = request.data.get('chunk_number', 0)
        
        if not recording_id:
            return Response(
                {'error': 'recording_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if not audio_file:
            return Response(
                {'error': 'audio file is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Read audio data
        audio_data = audio_file.read()
        
        service = RecordingService(request.tenant)
        result = service.upload_audio_chunk(
            recording_id=recording_id,
            audio_data=audio_data,
            chunk_number=chunk_number,
        )
        
        if result.get("success"):
            return Response(result, status=status.HTTP_200_OK)
        else:
            return Response(result, status=status.HTTP_400_BAD_REQUEST)


class MinutesListView(TenantOwnerRequiredMixin, APIView):
    """List all minutes for tenant."""
    
    authentication_classes = [SupabaseJWTAuthentication]
    permission_classes = []
    
    def get(self, request):
        """List minutes."""
        minutes = MeetingMinutes.objects.for_tenant(request.tenant).order_by(
            '-generated_at'
        )
        
        results = []
        for minute in minutes:
            results.append({
                'id': str(minute.id),
                'recording_id': str(minute.recording.id),
                'calendar_event_id': (
                    str(minute.calendar_event.id) if minute.calendar_event else None
                ),
                'generated_at': minute.generated_at.isoformat(),
                'format': minute.format,
                'has_extracted_data': bool(minute.extracted_data),
            })
        
        return Response({
            'success': True,
            'minutes': results,
            'count': len(results),
        })


class DownloadTranscriptionView(TenantOwnerRequiredMixin, APIView):
    """Download raw transcription."""
    
    authentication_classes = [SupabaseJWTAuthentication]
    permission_classes = []
    
    def get(self, request, recording_id):
        """Download transcription as text file."""
        try:
            recording = MeetingRecording.objects.for_tenant(request.tenant).get(
                id=recording_id
            )
        except MeetingRecording.DoesNotExist:
            return Response(
                {'error': 'Recording not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        try:
            transcription = recording.transcription
        except Exception:
            return Response(
                {'error': 'Transcription not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Create HTTP response with transcription
        response = HttpResponse(
            transcription.raw_text,
            content_type='text/plain; charset=utf-8'
        )
        response['Content-Disposition'] = (
            f'attachment; filename="transcription_{recording_id}.txt"'
        )
        
        return response


class DownloadMinutesView(TenantOwnerRequiredMixin, APIView):
    """Download structured minutes."""
    
    authentication_classes = [SupabaseJWTAuthentication]
    permission_classes = []
    
    def get(self, request, minutes_id):
        """Download minutes in requested format."""
        format_type = request.query_params.get('format', 'markdown')
        
        try:
            minutes = MeetingMinutes.objects.for_tenant(request.tenant).get(
                id=minutes_id
            )
        except MeetingMinutes.DoesNotExist:
            return Response(
                {'error': 'Minutes not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Return as markdown (default)
        if format_type == 'markdown':
            response = HttpResponse(
                minutes.structured_content,
                content_type='text/markdown; charset=utf-8'
            )
            response['Content-Disposition'] = (
                f'attachment; filename="minutes_{minutes_id}.md"'
            )
            return response
        
        # TODO: Add PDF and HTML formats
        else:
            return Response(
                {'error': f'Format {format_type} not yet supported. Use "markdown".'},
                status=status.HTTP_400_BAD_REQUEST
            )

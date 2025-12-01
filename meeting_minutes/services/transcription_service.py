"""
Transcription Service - Handles audio transcription using external APIs.
"""
from __future__ import annotations

import logging
import os
import tempfile
from typing import Dict, Any, Optional

from django.conf import settings
from django.utils import timezone

from meeting_minutes.models import MeetingRecording, Transcription, ProcessingStatus
from meeting_minutes.services.storage_service import StorageService

logger = logging.getLogger(__name__)


class TranscriptionService:
    """Service for transcribing audio files."""
    
    def __init__(self, tenant):
        """
        Initialize transcription service.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
        self.config = getattr(settings, 'MEETING_MINUTES_CONFIG', {})
        self.service_name = self.config.get('transcription_service', 'whisper')
    
    def transcribe(self, recording: MeetingRecording) -> Transcription:
        """
        Transcribe audio file for a recording.
        
        Args:
            recording: MeetingRecording instance
        
        Returns:
            Transcription instance
        
        Raises:
            Exception: If transcription fails
        """
        # Update processing status
        try:
            processing_status = ProcessingStatus.objects.get(recording=recording)
            processing_status.update_progress(
                step="transcribing",
                percentage=10,
                message="Downloading audio file...",
            )
        except ProcessingStatus.DoesNotExist:
            pass
        
        # Download audio file
        storage = StorageService.get_backend(recording.storage_backend)
        
        if not recording.audio_file_path:
            raise ValueError("No audio file path found for recording")
        
        try:
            audio_data = storage.download_file(recording.audio_file_path)
        except FileNotFoundError:
            raise ValueError(f"Audio file not found: {recording.audio_file_path}")
        
        # Update status
        try:
            processing_status = ProcessingStatus.objects.get(recording=recording)
            processing_status.update_progress(
                step="transcribing",
                percentage=30,
                message="Transcribing audio...",
            )
        except ProcessingStatus.DoesNotExist:
            pass
        
        # Transcribe based on service
        if self.service_name == 'whisper':
            transcription_result = self._transcribe_with_whisper(audio_data)
        else:
            raise ValueError(f"Unknown transcription service: {self.service_name}")
        
        # Create Transcription model
        transcription = Transcription.objects.create(
            tenant=self.tenant,
            recording=recording,
            raw_text=transcription_result['text'],
            word_count=len(transcription_result['text'].split()),
            language_detected=transcription_result.get('language', 'en'),
            transcription_service=self.service_name,
            transcribed_at=timezone.now(),
            confidence_score=transcription_result.get('confidence'),
            metadata=transcription_result.get('metadata', {}),
        )
        
        # Update recording status
        recording.status = MeetingRecording.STATUS_TRANSCRIBED
        recording.save(update_fields=["status"])
        
        # Update processing status
        try:
            processing_status = ProcessingStatus.objects.get(recording=recording)
            processing_status.update_progress(
                step="transcribed",
                percentage=60,
                message="Transcription completed. Generating minutes...",
            )
        except ProcessingStatus.DoesNotExist:
            pass
        
        logger.info(f"Transcription completed for recording {recording.id}")
        
        return transcription
    
    def _transcribe_with_whisper(self, audio_data: bytes) -> Dict[str, Any]:
        """
        Transcribe using OpenAI Whisper API.
        
        Args:
            audio_data: Audio file data as bytes
        
        Returns:
            Dict with transcription result
        """
        try:
            import openai
        except ImportError:
            raise ImportError(
                "openai package is required for Whisper transcription. "
                "Install it with: pip install openai"
            )
        
        # Get API key
        api_key = getattr(settings, 'OPENAI_API_KEY', None) or \
                  self.config.get('openai_api_key')
        
        if not api_key:
            raise ValueError(
                "OPENAI_API_KEY not configured. "
                "Set it in settings or MEETING_MINUTES_CONFIG."
            )
        
        client = openai.OpenAI(api_key=api_key)
        
        # Save audio data to temporary file
        with tempfile.NamedTemporaryFile(suffix='.webm', delete=False) as temp_file:
            temp_file.write(audio_data)
            temp_file_path = temp_file.name
        
        try:
            # Transcribe
            model = self.config.get('whisper_model', 'whisper-1')
            
            with open(temp_file_path, 'rb') as audio_file:
                response = client.audio.transcriptions.create(
                    model=model,
                    file=audio_file,
                    response_format="verbose_json",
                )
            
            # Extract result
            result = {
                'text': response.text,
                'language': getattr(response, 'language', 'en'),
                'duration': getattr(response, 'duration', None),
                'metadata': {
                    'model': model,
                }
            }
            
            logger.info(
                f"Whisper transcription completed: {len(result['text'])} characters, "
                f"language: {result['language']}"
            )
            
            return result
            
        finally:
            # Clean up temporary file
            try:
                os.unlink(temp_file_path)
            except Exception as e:
                logger.warning(f"Error deleting temp file: {e}")


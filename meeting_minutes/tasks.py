"""
Background Tasks for Meeting Minutes Processing.

Currently uses threading (simple, no dependencies).
Future: Can migrate to Celery for better scalability.
"""
from __future__ import annotations

import logging
import threading
from typing import Optional

from django.utils import timezone

from meeting_minutes.models import MeetingRecording, ProcessingStatus

logger = logging.getLogger(__name__)


def process_recording_async(recording_id: str) -> None:
    """
    Process recording in background thread.
    
    This function:
    1. Transcribes the audio
    2. Generates structured minutes
    3. Updates processing status throughout
    
    Args:
        recording_id: Recording UUID as string
    """
    def _process():
        try:
            recording = MeetingRecording.objects.get(id=recording_id)
            
            # Step 1: Update status to processing
            recording.status = MeetingRecording.STATUS_PROCESSING
            recording.save(update_fields=["status"])
            
            try:
                processing_status = ProcessingStatus.objects.get(recording=recording)
                processing_status.update_progress(
                    step="processing",
                    percentage=5,
                    status_message="Starting transcription...",
                )
            except ProcessingStatus.DoesNotExist:
                processing_status = ProcessingStatus.objects.create(
                    tenant=recording.tenant,
                    recording=recording,
                    current_step="processing",
                    progress_percentage=5,
                    status_message="Starting transcription...",
                )
            
            # Step 2: Transcribe
            from meeting_minutes.services.transcription_service import TranscriptionService
            transcription_service = TranscriptionService(recording.tenant)
            
            transcription = transcription_service.transcribe(recording)
            
            logger.info(f"Transcription completed for recording {recording.id}")
            
            # Step 3: Generate minutes
            from meeting_minutes.services.minutes_generator import MinutesGenerator
            generator = MinutesGenerator(recording.tenant)
            
            minutes = generator.generate_minutes(transcription, recording)
            
            logger.info(f"Minutes generated for recording {recording.id}")
            
        except MeetingRecording.DoesNotExist:
            logger.error(f"Recording {recording_id} not found")
        except Exception as e:
            logger.error(
                f"Error processing recording {recording_id}: {e}",
                exc_info=True
            )
            # Update status to failed
            try:
                recording = MeetingRecording.objects.get(id=recording_id)
                recording.status = MeetingRecording.STATUS_FAILED
                recording.save(update_fields=["status"])
                
                processing_status, _ = ProcessingStatus.objects.get_or_create(
                    tenant=recording.tenant,
                    recording=recording,
                )
                processing_status.current_step = "failed"
                processing_status.error_message = str(e)
                processing_status.save(
                    update_fields=["current_step", "error_message"]
                )
            except Exception as save_error:
                logger.error(f"Error updating failed status: {save_error}")
    
    # Start background thread
    thread = threading.Thread(target=_process, daemon=True)
    thread.start()
    logger.info(f"Started background processing thread for recording {recording_id}")


def cleanup_old_audio_files():
    """
    Delete audio files older than retention period (default: 48 hours).
    
    This should be called periodically (e.g., via cron or scheduled task).
    """
    from datetime import timedelta
    from django.conf import settings
    
    retention_hours = getattr(
        settings,
        'MEETING_MINUTES_CONFIG',
        {}
    ).get('audio_retention_hours', 48)
    
    cutoff_time = timezone.now() - timedelta(hours=retention_hours)
    
    recordings = MeetingRecording.objects.filter(
        recording_ended_at__lt=cutoff_time,
        status__in=[
            MeetingRecording.STATUS_TRANSCRIBED,
            MeetingRecording.STATUS_FAILED
        ],
        audio_file_path__isnull=False,
    ).exclude(audio_file_path="")
    
    logger.info(f"Found {recordings.count()} recordings to clean up")
    
    from meeting_minutes.services.storage_service import StorageService
    
    deleted_count = 0
    for recording in recordings:
        try:
            storage = StorageService.get_backend(recording.storage_backend)
            if storage.file_exists(recording.audio_file_path):
                if storage.delete_file(recording.audio_file_path):
                    recording.audio_file_path = ""
                    recording.save(update_fields=["audio_file_path"])
                    deleted_count += 1
                    logger.info(f"Deleted audio for recording {recording.id}")
        except Exception as e:
            logger.error(
                f"Error deleting audio for recording {recording.id}: {e}",
                exc_info=True
            )
    
    logger.info(f"Cleanup completed: {deleted_count} audio files deleted")


# TODO: Celery task version (for future migration)
# from celery import shared_task
#
# @shared_task
# def process_recording_task(recording_id: str):
#     """Celery task version of process_recording_async."""
#     process_recording_async(recording_id)
#
# @shared_task
# def cleanup_audio_files_task():
#     """Celery task version of cleanup_old_audio_files."""
#     cleanup_old_audio_files()


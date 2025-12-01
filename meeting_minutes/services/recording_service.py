"""
Recording Service - Manages meeting recording sessions.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict, Optional

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from meeting_minutes.models import MeetingRecording, ProcessingStatus
from meeting_minutes.services.storage_service import StorageService
from tenancy.models import CalendarEvent

logger = logging.getLogger(__name__)


class RecordingService:
    """Service for managing recording sessions."""
    
    def __init__(self, tenant):
        """
        Initialize recording service.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
    
    def start_recording(
        self,
        calendar_event_id: Optional[str] = None,
        started_by: str = "user"
    ) -> Dict[str, Any]:
        """
        Start a new recording session.
        
        Args:
            calendar_event_id: Optional calendar event ID to link recording
            started_by: How recording was started ('user' or 'chat')
        
        Returns:
            Dict with success status and recording_id
        """
        try:
            # Check if there's already an active recording
            active_recording = MeetingRecording.objects.for_tenant(self.tenant).filter(
                status=MeetingRecording.STATUS_RECORDING
            ).first()
            
            if active_recording:
                return {
                    "success": False,
                    "error": "A recording is already in progress",
                    "recording_id": str(active_recording.id),
                }
            
            # Get calendar event if provided
            calendar_event = None
            if calendar_event_id:
                try:
                    calendar_event = CalendarEvent.objects.for_tenant(self.tenant).get(
                        id=calendar_event_id
                    )
                except CalendarEvent.DoesNotExist:
                    logger.warning(f"Calendar event {calendar_event_id} not found")
            
            # Create recording
            with transaction.atomic():
                recording = MeetingRecording.objects.create(
                    tenant=self.tenant,
                    calendar_event=calendar_event,
                    recording_started_at=timezone.now(),
                    status=MeetingRecording.STATUS_RECORDING,
                    started_by=started_by,
                )
                
                # Create processing status
                ProcessingStatus.objects.create(
                    tenant=self.tenant,
                    recording=recording,
                    current_step="recording",
                    progress_percentage=0,
                    status_message="Recording in progress...",
                )
            
            logger.info(f"Started recording {recording.id} for tenant {self.tenant.id}")
            
            return {
                "success": True,
                "recording_id": str(recording.id),
                "status": recording.status,
                "message": "Recording started successfully",
            }
            
        except Exception as e:
            logger.error(f"Error starting recording: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }
    
    def stop_recording(self, recording_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Stop an active recording session.
        
        Args:
            recording_id: Recording ID (if None, stops active recording)
        
        Returns:
            Dict with success status and recording info
        """
        try:
            # Get recording
            if recording_id:
                recording = MeetingRecording.objects.for_tenant(self.tenant).get(
                    id=recording_id
                )
            else:
                # Get active recording
                recording = MeetingRecording.objects.for_tenant(self.tenant).filter(
                    status=MeetingRecording.STATUS_RECORDING
                ).first()
            
            if not recording:
                return {
                    "success": False,
                    "error": "No active recording found",
                }
            
            if recording.status != MeetingRecording.STATUS_RECORDING:
                return {
                    "success": False,
                    "error": f"Recording is not active (status: {recording.status})",
                }
            
            # Stop recording
            with transaction.atomic():
                recording.recording_ended_at = timezone.now()
                recording.status = MeetingRecording.STATUS_STOPPED
                recording.save()
                
                # Update processing status
                processing_status, _ = ProcessingStatus.objects.get_or_create(
                    tenant=self.tenant,
                    recording=recording,
                )
                processing_status.update_progress(
                    step="processing",
                    percentage=5,
                    message="Recording stopped. Preparing for processing...",
                )
            
            # Calculate duration
            duration = None
            if recording.recording_ended_at and recording.recording_started_at:
                duration = int(
                    (recording.recording_ended_at - recording.recording_started_at).total_seconds()
                )
                recording.duration_seconds = duration
                recording.save(update_fields=["duration_seconds"])
            
            logger.info(f"Stopped recording {recording.id}, duration: {duration}s")
            
            # Trigger background processing
            from meeting_minutes.tasks import process_recording_async
            process_recording_async(str(recording.id))
            
            return {
                "success": True,
                "recording_id": str(recording.id),
                "status": recording.status,
                "duration_seconds": duration,
                "message": "Recording stopped. Processing started.",
            }
            
        except MeetingRecording.DoesNotExist:
            return {
                "success": False,
                "error": "Recording not found",
            }
        except Exception as e:
            logger.error(f"Error stopping recording: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }
    
    def get_status(self, recording_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Get recording and processing status.
        
        Args:
            recording_id: Recording ID (if None, gets active recording)
        
        Returns:
            Dict with recording status and processing progress
        """
        try:
            # Get recording
            if recording_id:
                recording = MeetingRecording.objects.for_tenant(self.tenant).get(
                    id=recording_id
                )
            else:
                # Get active or most recent recording
                recording = MeetingRecording.objects.for_tenant(self.tenant).order_by(
                    '-recording_started_at'
                ).first()
            
            if not recording:
                return {
                    "success": False,
                    "error": "No recording found",
                }
            
            # Get processing status
            try:
                processing_status = ProcessingStatus.objects.get(recording=recording)
            except ProcessingStatus.DoesNotExist:
                processing_status = None
            
            result = {
                "success": True,
                "recording_id": str(recording.id),
                "status": recording.status,
                "recording_started_at": recording.recording_started_at.isoformat(),
                "recording_ended_at": (
                    recording.recording_ended_at.isoformat()
                    if recording.recording_ended_at
                    else None
                ),
                "duration_seconds": recording.duration_seconds,
            }
            
            # Add processing status if available
            if processing_status:
                result.update({
                    "processing": {
                        "current_step": processing_status.current_step,
                        "progress_percentage": processing_status.progress_percentage,
                        "status_message": processing_status.status_message,
                        "error_message": processing_status.error_message or None,
                    }
                })
            
            # Check if minutes are ready
            if hasattr(recording, 'minutes'):
                result["minutes_ready"] = True
                result["minutes_id"] = str(recording.minutes.id)
            else:
                result["minutes_ready"] = False
            
            return result
            
        except MeetingRecording.DoesNotExist:
            return {
                "success": False,
                "error": "Recording not found",
            }
        except Exception as e:
            logger.error(f"Error getting recording status: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }
    
    def upload_audio_chunk(
        self,
        recording_id: str,
        audio_data: bytes,
        chunk_number: int = 0,
        file_extension: str = "webm"
    ) -> Dict[str, Any]:
        """
        Upload audio chunk for a recording.
        
        Args:
            recording_id: Recording ID
            audio_data: Audio file data as bytes
            chunk_number: Chunk number (0-based)
            file_extension: File extension (default: 'webm')
        
        Returns:
            Dict with success status
        """
        try:
            recording = MeetingRecording.objects.for_tenant(self.tenant).get(
                id=recording_id
            )
            
            # Generate file path
            file_path = f"{self.tenant.id}/{recording.id}/audio.{file_extension}"
            
            # Get storage backend
            storage = StorageService.get_backend(recording.storage_backend)
            
            # Upload file (for now, overwrite with latest chunk)
            # TODO: Implement chunked upload for large files
            stored_path = storage.upload_file(audio_data, file_path)
            
            # Update recording
            recording.audio_file_path = stored_path
            file_size_mb = len(audio_data) / (1024 * 1024)
            recording.file_size_mb = file_size_mb
            recording.save(update_fields=["audio_file_path", "file_size_mb"])
            
            logger.info(
                f"Uploaded audio chunk {chunk_number} for recording {recording.id} "
                f"({file_size_mb:.2f} MB)"
            )
            
            return {
                "success": True,
                "file_path": stored_path,
                "file_size_mb": file_size_mb,
            }
            
        except MeetingRecording.DoesNotExist:
            return {
                "success": False,
                "error": "Recording not found",
            }
        except Exception as e:
            logger.error(f"Error uploading audio chunk: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }


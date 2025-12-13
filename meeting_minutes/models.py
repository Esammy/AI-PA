"""
Meeting Minutes Models - Recording, Transcription, and Minutes Generation.
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any, Optional

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone

from tenancy.models import TenantAwareModel, TimeStampedModel, TenantScopedManager

logger = logging.getLogger(__name__)


class MeetingRecording(TenantAwareModel):
    """Tracks audio recording session for a meeting."""
    
    STATUS_RECORDING = "recording"
    STATUS_STOPPED = "stopped"
    STATUS_PROCESSING = "processing"
    STATUS_TRANSCRIBED = "transcribed"
    STATUS_FAILED = "failed"
    
    STATUS_CHOICES = [
        (STATUS_RECORDING, "Recording"),
        (STATUS_STOPPED, "Stopped"),
        (STATUS_PROCESSING, "Processing"),
        (STATUS_TRANSCRIBED, "Transcribed"),
        (STATUS_FAILED, "Failed"),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Link to calendar event (optional)
    calendar_event = models.ForeignKey(
        'tenancy.CalendarEvent',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recordings",
    )
    
    # Recording metadata
    recording_started_at = models.DateTimeField(default=timezone.now)
    recording_ended_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_RECORDING,
    )
    
    # Storage information
    audio_file_path = models.CharField(max_length=500, blank=True)
    storage_backend = models.CharField(max_length=20, default="local")  # 'local' or 's3'
    file_size_mb = models.FloatField(null=True, blank=True)
    duration_seconds = models.IntegerField(null=True, blank=True)
    
    # Auto-deletion (48 hours after recording ends)
    scheduled_deletion_at = models.DateTimeField(null=True, blank=True)
    
    # Metadata
    started_by = models.CharField(
        max_length=20,
        default="user",
        help_text="How recording was started: 'user' (UI) or 'chat' (command)"
    )
    metadata = models.JSONField(default=dict, blank=True)
    
    objects: TenantScopedManager = TenantScopedManager()
    
    class Meta:
        db_table = "meeting_recordings"
        ordering = ["-recording_started_at"]
        indexes = [
            models.Index(fields=("tenant", "status")),
            models.Index(fields=("tenant", "recording_started_at")),
            models.Index(fields=("scheduled_deletion_at",)),
        ]
    
    def __str__(self) -> str:
        return f"Recording {self.id} - {self.get_status_display()}"
    
    def clean(self):
        """Validate model data."""
        if self.recording_ended_at and self.recording_started_at:
            if self.recording_ended_at < self.recording_started_at:
                raise ValidationError("Recording end time cannot be before start time")
    
    def save(self, *args, **kwargs):
        """Override save to set scheduled deletion time."""
        if self.recording_ended_at and not self.scheduled_deletion_at:
            # Set deletion 48 hours after recording ends
            retention_hours = getattr(
                settings,
                'MEETING_MINUTES_CONFIG',
                {}
            ).get('audio_retention_hours', 48)
            self.scheduled_deletion_at = self.recording_ended_at + timedelta(hours=retention_hours)
        
        self.full_clean()
        return super().save(*args, **kwargs)
    
    @property
    def is_active(self) -> bool:
        """Check if recording is currently active."""
        return self.status == self.STATUS_RECORDING
    
    @property
    def needs_processing(self) -> bool:
        """Check if recording needs processing."""
        return self.status == self.STATUS_STOPPED


class Transcription(TenantAwareModel):
    """Word-for-word transcription of meeting."""
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recording = models.OneToOneField(
        MeetingRecording,
        on_delete=models.CASCADE,
        related_name="transcription",
    )
    
    # Transcription content
    raw_text = models.TextField(help_text="Full word-for-word transcription")
    word_count = models.IntegerField(default=0)
    language_detected = models.CharField(max_length=10, default="en")
    transcription_service = models.CharField(
        max_length=50,
        help_text="Service used: 'whisper', 'google', etc."
    )
    transcribed_at = models.DateTimeField(default=timezone.now)
    confidence_score = models.FloatField(null=True, blank=True)
    
    # Advanced features (optional)
    speaker_segments = models.JSONField(
        default=list,
        blank=True,
        help_text="Speaker diarization data"
    )
    timestamps = models.JSONField(
        default=list,
        blank=True,
        help_text="Word-level timestamps"
    )
    metadata = models.JSONField(default=dict, blank=True)
    
    objects: TenantScopedManager = TenantScopedManager()
    
    class Meta:
        db_table = "transcriptions"
        ordering = ["-transcribed_at"]
    
    def __str__(self) -> str:
        return f"Transcription for {self.recording.id}"
    
    def save(self, *args, **kwargs):
        """Override save to update word count."""
        if self.raw_text:
            self.word_count = len(self.raw_text.split())
        return super().save(*args, **kwargs)


class MeetingMinutes(TenantAwareModel):
    """Structured minutes document generated by LLM."""
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recording = models.OneToOneField(
        MeetingRecording,
        on_delete=models.CASCADE,
        related_name="minutes",
    )
    transcription = models.OneToOneField(
        Transcription,
        on_delete=models.CASCADE,
        related_name="minutes",
    )
    calendar_event = models.ForeignKey(
        'tenancy.CalendarEvent',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="minutes",
    )
    
    # Structured content
    structured_content = models.TextField(
        help_text="LLM-generated structured minutes (Markdown format)"
    )
    format = models.CharField(
        max_length=20,
        default="markdown",
        help_text="Format: 'markdown', 'html', 'pdf'"
    )
    
    # LLM tracking
    llm_provider = models.CharField(max_length=50)
    llm_model = models.CharField(max_length=100)
    version = models.IntegerField(default=1)
    generated_at = models.DateTimeField(default=timezone.now)
    
    # Extracted structured data
    extracted_data = models.JSONField(
        default=dict,
        blank=True,
        help_text="Structured data: agenda_items, key_decisions, action_items, etc."
    )
    metadata = models.JSONField(default=dict, blank=True)
    
    objects: TenantScopedManager = TenantScopedManager()
    
    class Meta:
        db_table = "meeting_minutes"
        ordering = ["-generated_at"]
        indexes = [
            models.Index(fields=("tenant", "generated_at")),
        ]
    
    def __str__(self) -> str:
        return f"Minutes for {self.recording.id} (v{self.version})"


class ProcessingStatus(TenantAwareModel):
    """Tracks processing status for real-time UI updates."""
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recording = models.OneToOneField(
        MeetingRecording,
        on_delete=models.CASCADE,
        related_name="processing_status",
    )
    
    # Status tracking
    current_step = models.CharField(
        max_length=50,
        default="uploading",
        help_text="Current processing step"
    )
    progress_percentage = models.IntegerField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)]
    )
    status_message = models.CharField(max_length=200, blank=True)
    
    # Timestamps
    last_updated_at = models.DateTimeField(auto_now=True)
    
    # Error tracking
    error_message = models.TextField(blank=True)
    
    objects: TenantScopedManager = TenantScopedManager()
    
    class Meta:
        db_table = "processing_statuses"
        ordering = ["-last_updated_at"]
    
    def __str__(self) -> str:
        return f"Status for {self.recording.id}: {self.current_step} ({self.progress_percentage}%)"
    
    def update_progress(self, step: str, percentage: int, message: str = ""):
        """Update processing progress."""
        self.current_step = step
        self.progress_percentage = percentage
        self.status_message = message
        self.last_updated_at = timezone.now()
        self.save(update_fields=["current_step", "progress_percentage", "status_message", "last_updated_at"])

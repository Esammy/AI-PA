"""
Django Admin configuration for Meeting Minutes models.
"""
from django.contrib import admin

from meeting_minutes.models import (
    MeetingRecording,
    Transcription,
    MeetingMinutes,
    ProcessingStatus,
)


@admin.register(MeetingRecording)
class MeetingRecordingAdmin(admin.ModelAdmin):
    """Admin for MeetingRecording model."""
    
    list_display = [
        'id',
        'tenant',
        'status',
        'recording_started_at',
        'recording_ended_at',
        'duration_seconds',
        'started_by',
    ]
    list_filter = ['status', 'started_by', 'recording_started_at']
    search_fields = ['id', 'tenant__name']
    readonly_fields = [
        'id',
        'created_at',
        'updated_at',
        'recording_started_at',
        'recording_ended_at',
        'scheduled_deletion_at',
    ]
    
    fieldsets = (
        ('Basic Info', {
            'fields': ('id', 'tenant', 'calendar_event', 'status')
        }),
        ('Recording Details', {
            'fields': (
                'recording_started_at',
                'recording_ended_at',
                'duration_seconds',
                'started_by',
            )
        }),
        ('Storage', {
            'fields': (
                'audio_file_path',
                'storage_backend',
                'file_size_mb',
            )
        }),
        ('Metadata', {
            'fields': ('scheduled_deletion_at', 'metadata'),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )


@admin.register(Transcription)
class TranscriptionAdmin(admin.ModelAdmin):
    """Admin for Transcription model."""
    
    list_display = [
        'id',
        'recording',
        'word_count',
        'language_detected',
        'transcription_service',
        'transcribed_at',
    ]
    list_filter = ['transcription_service', 'language_detected', 'transcribed_at']
    search_fields = ['recording__id', 'raw_text']
    readonly_fields = [
        'id',
        'recording',
        'transcribed_at',
        'word_count',
    ]
    
    fieldsets = (
        ('Basic Info', {
            'fields': ('id', 'tenant', 'recording')
        }),
        ('Content', {
            'fields': ('raw_text', 'word_count', 'language_detected')
        }),
        ('Metadata', {
            'fields': (
                'transcription_service',
                'transcribed_at',
                'confidence_score',
            )
        }),
        ('Advanced', {
            'fields': ('speaker_segments', 'timestamps', 'metadata'),
            'classes': ('collapse',)
        }),
    )


@admin.register(MeetingMinutes)
class MeetingMinutesAdmin(admin.ModelAdmin):
    """Admin for MeetingMinutes model."""
    
    list_display = [
        'id',
        'recording',
        'format',
        'llm_provider',
        'version',
        'generated_at',
    ]
    list_filter = ['format', 'llm_provider', 'generated_at']
    search_fields = ['recording__id', 'structured_content']
    readonly_fields = [
        'id',
        'generated_at',
    ]
    
    fieldsets = (
        ('Basic Info', {
            'fields': ('id', 'tenant', 'recording', 'transcription', 'calendar_event')
        }),
        ('Content', {
            'fields': ('structured_content', 'format')
        }),
        ('LLM Info', {
            'fields': ('llm_provider', 'llm_model', 'version', 'generated_at')
        }),
        ('Extracted Data', {
            'fields': ('extracted_data', 'metadata'),
            'classes': ('collapse',)
        }),
    )


@admin.register(ProcessingStatus)
class ProcessingStatusAdmin(admin.ModelAdmin):
    """Admin for ProcessingStatus model."""
    
    list_display = [
        'id',
        'recording',
        'current_step',
        'progress_percentage',
        'last_updated_at',
    ]
    list_filter = ['current_step', 'last_updated_at']
    search_fields = ['recording__id', 'status_message']
    readonly_fields = [
        'id',
        'last_updated_at',
    ]
    
    fieldsets = (
        ('Basic Info', {
            'fields': ('id', 'tenant', 'recording')
        }),
        ('Status', {
            'fields': (
                'current_step',
                'progress_percentage',
                'status_message',
            )
        }),
        ('Error Info', {
            'fields': ('error_message',),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('last_updated_at',),
            'classes': ('collapse',)
        }),
    )

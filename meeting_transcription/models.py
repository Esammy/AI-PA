from django.db import models
import uuid
from django.utils import timezone
from tenancy.models import TenantAwareModel, TenantUser


class Meeting(TenantAwareModel):
    """Tenant-scoped meeting record for storing finalized transcripts."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    owner = models.ForeignKey(
        TenantUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='meetings',
        help_text='Optional tenant user who started the meeting',
    )

    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    # Final aggregated transcript (saved after session finalization)
    final_transcript = models.TextField(blank=True, default='')
    
    # LLM-enhanced transcripts
    formatted_transcript = models.TextField(blank=True, default='', help_text='LLM-corrected transcript with proper grammar and punctuation')
    summary_transcript = models.TextField(blank=True, default='', help_text='LLM-generated summary with key points and action items')

    # AssemblyAI session / reference id (if provided by adapter)
    assemblyai_session_id = models.CharField(max_length=255, blank=True, default='')

    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'meeting_transcription_meetings'
        indexes = [models.Index(fields=['tenant', 'started_at']), models.Index(fields=['tenant', 'owner'])]
        ordering = ['-started_at']

    def __str__(self) -> str:
        return f"{self.title} ({self.tenant})"


class TranscriptSegment(models.Model):
    """Individual transcript segments (interim and final) tied to a Meeting.

    We keep these primarily for audit / speaker labeling and to support
    incremental UI updates. Final segments will be marked with type='final'.
    """

    TYPE_INTERIM = 'interim'
    TYPE_FINAL = 'final'
    TYPE_CHOICES = [(TYPE_INTERIM, 'Interim'), (TYPE_FINAL, 'Final')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name='segments')
    type = models.CharField(max_length=10, choices=TYPE_CHOICES, default=TYPE_INTERIM)
    text = models.TextField(blank=True, default='')

    # Timestamps in seconds relative to meeting.started_at (optional)
    start_time = models.FloatField(null=True, blank=True)
    end_time = models.FloatField(null=True, blank=True)

    # Optional speaker label (free-text)
    speaker = models.CharField(max_length=100, blank=True, default='')

    # Additional raw payload or metadata from AssemblyAI
    raw = models.JSONField(default=dict, blank=True)

    sequence = models.IntegerField(default=0)

    class Meta:
        db_table = 'meeting_transcription_segments'
        indexes = [models.Index(fields=['meeting', 'type', 'sequence'])]
        ordering = ['meeting', 'sequence']

    def __str__(self) -> str:
        return f"[{self.type}] {self.text[:60]}..."
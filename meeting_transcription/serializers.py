"""
Serializers for meeting transcription models.
"""
from rest_framework import serializers
from .models import Meeting, TranscriptSegment


class TranscriptSegmentSerializer(serializers.ModelSerializer):
    """Serializer for transcript segments."""
    
    class Meta:
        model = TranscriptSegment
        fields = [
            'id',
            'type',
            'text',
            'start_time',
            'end_time',
            'speaker',
            'sequence',
            'raw',
        ]
        read_only_fields = fields


class MeetingSerializer(serializers.ModelSerializer):
    """Serializer for meeting records."""
    segments = TranscriptSegmentSerializer(many=True, read_only=True)
    owner_email = serializers.EmailField(source='owner.email', read_only=True)
    transcript = serializers.SerializerMethodField()
    
    class Meta:
        model = Meeting
        fields = [
            'id',
            'title',
            'owner',
            'owner_email',
            'started_at',
            'ended_at',
            'final_transcript',
            'transcript',  # Computed field that falls back to segments
            'formatted_transcript',  # LLM-enhanced transcript
            'summary_transcript',  # LLM-generated summary
            'assemblyai_session_id',
            'metadata',
            'segments',
        ]
        read_only_fields = [
            'id',
            # owner was a writable PK over *all* TenantUsers, so a PATCH could
            # assign another tenant's user and leak their email via owner_email.
            'owner',
            'started_at',
            'ended_at',
            'assemblyai_session_id',
            'metadata',
            'segments',
        ]
    
    def validate_final_transcript(self, value):
        """Allow final_transcript to be edited."""
        return value
    
    def get_transcript(self, obj):
        """Get transcript, falling back to segments if final_transcript is empty."""
        if obj.final_transcript:
            return obj.final_transcript
        
        # Fallback: reconstruct from segments
        final_segments = obj.segments.filter(type=TranscriptSegment.TYPE_FINAL).order_by('sequence')
        if final_segments.exists():
            return ' '.join(segment.text for segment in final_segments if segment.text.strip())
        
        return ''


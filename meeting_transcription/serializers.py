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
            'assemblyai_session_id',
            'metadata',
            'segments',
        ]
        read_only_fields = [
            'id',
            'started_at',
            'ended_at',
            'final_transcript',
            'assemblyai_session_id',
            'metadata',
            'segments',
        ]


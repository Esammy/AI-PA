import time
import uuid
import json
import base64
import hmac
import hashlib
from datetime import datetime, timezone

from django.conf import settings
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from tenancy.permissions import IsTenantMember
from rest_framework.views import APIView

from .models import Meeting, TranscriptSegment
from .serializers import MeetingSerializer, TranscriptSegmentSerializer
from .llm_service import TranscriptEnhancementService


class WSTokenView(APIView):
    """Return a short-lived HMAC-signed token for authenticating WebSocket connections.

    Response format:
      {
        "token": "<payload>.<signature>",
        "expires_in": 120,
        "expires_at": "2025-12-24T12:34:56Z"
      }
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        ttl = getattr(settings, 'WS_TOKEN_LIFETIME_SECONDS', 120)
        secret = getattr(settings, 'WS_TOKEN_SECRET', None) or settings.SECRET_KEY

        now = int(time.time())
        exp = now + int(ttl)

        # Use Supabase subject claim or the auth payload
        uid = getattr(request.user, 'claims', {}).get('sub') if hasattr(request, 'user') else None
        if not uid:
            # Try the raw auth payload from DRF's authenticate which returns (user, payload)
            _payload = getattr(request, 'auth', None)
            if isinstance(_payload, dict):
                uid = _payload.get('sub') or _payload.get('user_id')

        tenant_id = getattr(request, 'tenant_id', None)

        payload = {
            'uid': str(uid) if uid else None,
            'tenant': tenant_id,
            'exp': exp,
            'nonce': str(uuid.uuid4()),
        }

        payload_json = json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8')
        payload_b64 = base64.urlsafe_b64encode(payload_json).rstrip(b'=').decode('ascii')

        signature = hmac.new(secret.encode('utf-8'), payload_b64.encode('ascii'), hashlib.sha256).hexdigest()
        token = f"{payload_b64}.{signature}"

        expires_at = datetime.fromtimestamp(exp, tz=timezone.utc).isoformat()

        return Response({'token': token, 'expires_in': ttl, 'expires_at': expires_at})



def _int_param(request, name, default, minimum, maximum):
    """Parse an int query param safely: bad input -> default, then clamp.

    int() on raw params raised ValueError (500) for '?limit=abc', and a
    negative offset made queryset slicing raise AssertionError (500).
    """
    try:
        value = int(request.query_params.get(name, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))

class MeetingViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing meetings and their transcripts.
    
    Provides:
    - list: List all meetings for the tenant
    - retrieve: Get a specific meeting with transcript
    - update: Update meeting title and transcript
    - partial_update: Partially update meeting (PATCH)
    - destroy: Delete a meeting
    - search: Search meetings by title or transcript content
    """
    serializer_class = MeetingSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    # Meetings are created by the transcription WebSocket consumer. A REST
    # POST had no perform_create, so it saved a Meeting without a tenant and
    # failed with IntegrityError (500).
    http_method_names = ['get', 'put', 'patch', 'delete', 'head', 'options']
    
    def get_queryset(self):
        """Filter meetings by tenant."""
        tenant = getattr(self.request, 'tenant', None)
        if not tenant:
            return Meeting.objects.none()
        return Meeting.objects.for_tenant(tenant).order_by('-started_at')
    
    def list(self, request, *args, **kwargs):
        """List all meetings for the tenant."""
        queryset = self.get_queryset()
        
        # Optional filtering
        limit = _int_param(request, 'limit', 20, 1, 100)
        offset = _int_param(request, 'offset', 0, 0, 10**9)
        
        total = queryset.count()
        meetings = queryset[offset:offset + limit]
        
        serializer = self.get_serializer(meetings, many=True)
        
        return Response({
            'count': total,
            'results': serializer.data,
            'limit': limit,
            'offset': offset,
        })
    
    @action(detail=True, methods=['get'])
    def transcript(self, request, pk=None):
        """Get the full transcript for a meeting."""
        meeting = self.get_object()
        
        include_segments = request.query_params.get('include_segments', 'false').lower() == 'true'
        
        # Get transcript - use final_transcript if available, otherwise reconstruct from segments
        transcript_text = meeting.final_transcript
        if not transcript_text:
            # Fallback: reconstruct from segments
            final_segments = meeting.segments.filter(type=TranscriptSegment.TYPE_FINAL).order_by('sequence')
            if final_segments.exists():
                transcript_text = ' '.join(segment.text for segment in final_segments if segment.text.strip())
            else:
                transcript_text = ''
        
        data = {
            'id': str(meeting.id),
            'title': meeting.title,
            'started_at': meeting.started_at.isoformat() if meeting.started_at else None,
            'ended_at': meeting.ended_at.isoformat() if meeting.ended_at else None,
            'transcript': transcript_text,
            'transcript_length': len(transcript_text),
        }
        
        if include_segments:
            segments = meeting.segments.all().order_by('sequence')
            data['segments'] = TranscriptSegmentSerializer(segments, many=True).data
        
        return Response(data)
    
    @action(detail=False, methods=['get'])
    def search(self, request):
        """Search meetings by title or transcript content."""
        query = request.query_params.get('q', '').strip()
        if not query:
            return Response({
                'error': 'Query parameter "q" is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        queryset = self.get_queryset()
        
        # Search in title and transcript
        meetings = queryset.filter(
            final_transcript__icontains=query
        ) | queryset.filter(
            title__icontains=query
        )
        
        meetings = meetings.distinct().order_by('-started_at')[:20]
        
        serializer = self.get_serializer(meetings, many=True)
        
        return Response({
            'query': query,
            'count': len(meetings),
            'results': serializer.data,
        })
    
    @action(detail=False, methods=['get'])
    def recent(self, request):
        """Get recent meetings from the last N days."""
        from django.utils import timezone
        from datetime import timedelta
        
        days = _int_param(request, 'days', 7, 1, 365)
        limit = _int_param(request, 'limit', 5, 1, 100)
        
        cutoff_date = timezone.now() - timedelta(days=days)
        queryset = self.get_queryset().filter(started_at__gte=cutoff_date)[:limit]
        
        serializer = self.get_serializer(queryset, many=True)
        
        return Response({
            'days': days,
            'count': len(queryset),
            'results': serializer.data,
        })
    
    @action(detail=True, methods=['post'])
    def format_transcript(self, request, pk=None):
        """
        Format the meeting transcript using LLM.
        
        Returns the formatted transcript. If already formatted, returns cached version.
        Otherwise, processes with LLM and saves to database.
        
        Query Parameters:
            force (bool): If true, regenerate even if cached version exists
        """
        meeting = self.get_object()
        tenant = getattr(request, 'tenant', None)
        force = request.query_params.get('force', 'false').lower() == 'true'
        
        # Check if already formatted (unless force regeneration)
        if meeting.formatted_transcript and not force:
            return Response({
                'id': str(meeting.id),
                'formatted_transcript': meeting.formatted_transcript,
                'cached': True,
            })
        
        # Get the original transcript
        original_text = meeting.final_transcript
        if not original_text:
            # Fallback: reconstruct from segments
            final_segments = meeting.segments.filter(type=TranscriptSegment.TYPE_FINAL).order_by('sequence')
            if final_segments.exists():
                original_text = ' '.join(segment.text for segment in final_segments if segment.text.strip())
        
        if not original_text or not original_text.strip():
            return Response({
                'error': 'No transcript available to format'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            # Format using LLM
            formatted_text = TranscriptEnhancementService.format_transcript(
                original_text=original_text,
                tenant=tenant,
            )
            
            # Save to database
            meeting.formatted_transcript = formatted_text
            meeting.save(update_fields=['formatted_transcript'])
            
            return Response({
                'id': str(meeting.id),
                'formatted_transcript': formatted_text,
                'cached': False,
            })
            
        except ValueError as e:
            return Response({
                'error': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({
                'error': f'Failed to format transcript: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    @action(detail=True, methods=['post'])
    def summarize_transcript(self, request, pk=None):
        """
        Summarize the meeting transcript using LLM.
        
        Returns the summary with key points and action items.
        If already summarized, returns cached version.
        Otherwise, processes with LLM and saves to database.
        
        Query Parameters:
            force (bool): If true, regenerate even if cached version exists
        """
        meeting = self.get_object()
        tenant = getattr(request, 'tenant', None)
        force = request.query_params.get('force', 'false').lower() == 'true'
        
        # Check if already summarized (unless force regeneration)
        if meeting.summary_transcript and not force:
            return Response({
                'id': str(meeting.id),
                'summary_transcript': meeting.summary_transcript,
                'cached': True,
            })
        
        # Get the original transcript
        original_text = meeting.final_transcript
        if not original_text:
            # Fallback: reconstruct from segments
            final_segments = meeting.segments.filter(type=TranscriptSegment.TYPE_FINAL).order_by('sequence')
            if final_segments.exists():
                original_text = ' '.join(segment.text for segment in final_segments if segment.text.strip())
        
        if not original_text or not original_text.strip():
            return Response({
                'error': 'No transcript available to summarize'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            # Summarize using LLM
            summary_text = TranscriptEnhancementService.summarize_transcript(
                original_text=original_text,
                tenant=tenant,
            )
            
            # Save to database
            meeting.summary_transcript = summary_text
            meeting.save(update_fields=['summary_transcript'])
            
            return Response({
                'id': str(meeting.id),
                'summary_transcript': summary_text,
                'cached': False,
            })
            
        except ValueError as e:
            return Response({
                'error': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({
                'error': f'Failed to summarize transcript: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
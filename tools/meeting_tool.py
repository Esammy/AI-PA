"""
Meeting Tool - Provides access to meeting transcriptions for the boss chat agent.

Allows the boss chat agent to retrieve and analyze meeting transcriptions.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from datetime import datetime, timedelta

from django.utils import timezone
from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class MeetingTool(BaseTool):
    """
    Meeting Tool for accessing meeting transcriptions.
    
    Provides access to meeting transcriptions with permission-based control:
    - Boss: Can list meetings, get transcriptions, search meetings
    """
    
    def __init__(self, tenant, access_level: str = BaseTool.ACCESS_BOSS):
        super().__init__(tenant, access_level)
        # Only boss access is allowed for meeting transcriptions
        if access_level != self.ACCESS_BOSS:
            raise ValueError("MeetingTool only supports boss access level")
    
    def get_permissions(self) -> Dict[str, List[str]]:
        """
        Define allowed operations per access level.
        
        Returns:
            Dict mapping access level to allowed operations
        """
        return {
            self.ACCESS_BOSS: [
                "list_meetings",
                "get_meeting_transcript",
                "search_meetings",
                "get_recent_meetings",
            ],
            self.ACCESS_PUBLIC: [],  # Public users cannot access meetings
        }
    
    def list_meetings(
        self,
        limit: int = 10,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """
        List meetings for the tenant.
        
        Args:
            limit: Maximum number of meetings to return (default: 10)
            offset: Number of meetings to skip (default: 0)
        
        Returns:
            Dict with success status and list of meetings
        """
        self._check_permission("list_meetings")
        
        logger.info(f"Listing meetings for tenant {self.tenant.id}")
        
        try:
            # Lazy import to avoid circular dependency during app loading
            from meeting_transcription.models import Meeting
            
            meetings = Meeting.objects.for_tenant(self.tenant).order_by('-started_at')
            
            total_count = meetings.count()
            meetings_list = meetings[offset:offset + limit]
            
            meetings_data = []
            for meeting in meetings_list:
                meetings_data.append({
                    'id': str(meeting.id),
                    'title': meeting.title,
                    'started_at': meeting.started_at.isoformat() if meeting.started_at else None,
                    'ended_at': meeting.ended_at.isoformat() if meeting.ended_at else None,
                    'has_transcript': bool(meeting.final_transcript),
                    'transcript_length': len(meeting.final_transcript) if meeting.final_transcript else 0,
                    'owner': meeting.owner.email if meeting.owner else None,
                })
            
            return {
                'success': True,
                'meetings': meetings_data,
                'total': total_count,
                'limit': limit,
                'offset': offset,
            }
        
        except Exception as e:
            logger.error(f"Error listing meetings: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'meetings': [],
            }
    
    def get_meeting_transcript(
        self,
        meeting_title: Optional[str] = None,
        meeting_date: Optional[str] = None,
        include_segments: bool = False,
    ) -> Dict[str, Any]:
        """
        Get the full transcript for a specific meeting by title or date.
        
        Args:
            meeting_title: Title of the meeting (required if meeting_date not provided)
            meeting_date: Date of the meeting in ISO format (YYYY-MM-DD) or relative terms like "today", "yesterday" (optional)
            include_segments: If True, include individual transcript segments
        
        Returns:
            Dict with success status and meeting transcript data
        """
        self._check_permission("get_meeting_transcript")
        
        if not meeting_title and not meeting_date:
            return {
                'success': False,
                'error': 'Either meeting_title or meeting_date must be provided',
            }
        
        logger.info(f"Getting transcript for meeting: title={meeting_title}, date={meeting_date}")
        
        try:
            # Lazy import to avoid circular dependency during app loading
            from meeting_transcription.models import Meeting
            from meeting_transcription.models import TranscriptSegment
            from datetime import datetime, timedelta
            
            meeting = None
            queryset = Meeting.objects.for_tenant(self.tenant)
            
            # If date is provided, filter by date first
            if meeting_date:
                try:
                    # Handle relative dates
                    date_lower = meeting_date.lower().strip()
                    if date_lower == 'today':
                        target_date = timezone.now().date()
                    elif date_lower == 'yesterday':
                        target_date = (timezone.now() - timedelta(days=1)).date()
                    else:
                        # Try to parse as ISO date (YYYY-MM-DD)
                        target_date = datetime.strptime(meeting_date, '%Y-%m-%d').date()
                    
                    # Filter by date range (entire day)
                    start_datetime = timezone.make_aware(datetime.combine(target_date, datetime.min.time()))
                    end_datetime = timezone.make_aware(datetime.combine(target_date, datetime.max.time()))
                    queryset = queryset.filter(started_at__gte=start_datetime, started_at__lte=end_datetime)
                    logger.info(f"Filtering meetings by date: {target_date}")
                except ValueError:
                    # Invalid date format, ignore date filter
                    logger.warning(f"Invalid date format: {meeting_date}, ignoring date filter")
            
            # If title is provided, filter by title
            if meeting_title:
                # Try exact match first
                title_queryset = queryset.filter(title__iexact=meeting_title)
                if title_queryset.exists():
                    meeting = title_queryset.order_by('-started_at').first()
                    logger.info(f"Found meeting by exact title match '{meeting_title}': {meeting.id}")
                else:
                    # Try partial match
                    title_queryset = queryset.filter(title__icontains=meeting_title)
                    if title_queryset.exists():
                        meeting = title_queryset.order_by('-started_at').first()
                        logger.info(f"Found meeting by partial title match '{meeting_title}': {meeting.id}")
            else:
                # No title provided, just get the most recent meeting on that date
                if queryset.exists():
                    meeting = queryset.order_by('-started_at').first()
                    logger.info(f"Found most recent meeting on date: {meeting.id}")
            
            if not meeting:
                error_msg = "Meeting not found"
                if meeting_title:
                    error_msg += f" with title '{meeting_title}'"
                if meeting_date:
                    error_msg += f" on date '{meeting_date}'"
                return {
                    'success': False,
                    'error': error_msg,
                }
            
            # Reconstruct transcript from segments if final_transcript is empty
            from meeting_transcription.models import TranscriptSegment
            transcript_text = meeting.final_transcript
            if not transcript_text:
                final_segments = meeting.segments.filter(
                    type=TranscriptSegment.TYPE_FINAL
                ).order_by('sequence')
                if final_segments.exists():
                    transcript_text = ' '.join(seg.text for seg in final_segments if seg.text.strip())
                else:
                    transcript_text = ''
            
            result = {
                'success': True,
                'meeting': {
                    'id': str(meeting.id),
                    'title': meeting.title,
                    'started_at': meeting.started_at.isoformat() if meeting.started_at else None,
                    'ended_at': meeting.ended_at.isoformat() if meeting.ended_at else None,
                    'transcript': transcript_text,
                    'transcript_length': len(transcript_text),
                    'owner': meeting.owner.email if meeting.owner else None,
                },
            }
            
            if include_segments:
                segments = meeting.segments.all().order_by('sequence')
                result['meeting']['segments'] = [
                    {
                        'id': str(seg.id),
                        'type': seg.type,
                        'text': seg.text,
                        'start_time': seg.start_time,
                        'end_time': seg.end_time,
                        'speaker': seg.speaker,
                        'sequence': seg.sequence,
                    }
                    for seg in segments
                ]
            
            return result
        
        except Exception as e:
            logger.error(f"Error getting meeting transcript: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
            }
    
    def search_meetings(
        self,
        query: str,
        limit: int = 10,
    ) -> Dict[str, Any]:
        """
        Search meetings by title or transcript content.
        
        Args:
            query: Search query string
            limit: Maximum number of results to return
        
        Returns:
            Dict with success status and list of matching meetings
        """
        self._check_permission("search_meetings")
        
        logger.info(f"Searching meetings with query: {query}")
        
        try:
            # Lazy import to avoid circular dependency during app loading
            from meeting_transcription.models import Meeting
            
            # Search in title and transcript
            meetings = Meeting.objects.for_tenant(self.tenant).filter(
                final_transcript__icontains=query
            ) | Meeting.objects.for_tenant(self.tenant).filter(
                title__icontains=query
            )
            
            meetings = meetings.distinct().order_by('-started_at')[:limit]
            
            meetings_data = []
            for meeting in meetings:
                meetings_data.append({
                    'id': str(meeting.id),
                    'title': meeting.title,
                    'started_at': meeting.started_at.isoformat() if meeting.started_at else None,
                    'ended_at': meeting.ended_at.isoformat() if meeting.ended_at else None,
                    'transcript_preview': meeting.final_transcript[:200] + '...' if meeting.final_transcript and len(meeting.final_transcript) > 200 else (meeting.final_transcript or ''),
                })
            
            return {
                'success': True,
                'meetings': meetings_data,
                'query': query,
                'count': len(meetings_data),
            }
        
        except Exception as e:
            logger.error(f"Error searching meetings: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'meetings': [],
            }
    
    def get_recent_meetings(
        self,
        days: int = 7,
        limit: int = 5,
    ) -> Dict[str, Any]:
        """
        Get recent meetings from the last N days.
        
        Args:
            days: Number of days to look back (default: 7)
            limit: Maximum number of meetings to return (default: 5)
        
        Returns:
            Dict with success status and list of recent meetings
        """
        self._check_permission("get_recent_meetings")
        
        logger.info(f"Getting recent meetings from last {days} days")
        
        try:
            # Lazy import to avoid circular dependency during app loading
            from meeting_transcription.models import Meeting
            
            cutoff_date = timezone.now() - timedelta(days=days)
            
            meetings = Meeting.objects.for_tenant(self.tenant).filter(
                started_at__gte=cutoff_date
            ).order_by('-started_at')[:limit]
            
            meetings_data = []
            for meeting in meetings:
                meetings_data.append({
                    'id': str(meeting.id),
                    'title': meeting.title,
                    'started_at': meeting.started_at.isoformat() if meeting.started_at else None,
                    'ended_at': meeting.ended_at.isoformat() if meeting.ended_at else None,
                    'has_transcript': bool(meeting.final_transcript),
                    'transcript_length': len(meeting.final_transcript) if meeting.final_transcript else 0,
                })
            
            return {
                'success': True,
                'meetings': meetings_data,
                'days': days,
                'count': len(meetings_data),
            }
        
        except Exception as e:
            logger.error(f"Error getting recent meetings: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'meetings': [],
            }
    
    def get_tool_schema(self) -> Dict[str, Any]:
        """
        Get tool schema for LLM function calling.
        
        Returns tool schema in OpenAI function calling format.
        """
        return {
            "name": "meeting",
            "description": (
                "Access meeting transcriptions. Can list meetings, get transcripts, "
                "search meetings by content, and get recent meetings. "
                "Use this to help the boss understand what was discussed in past meetings."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["list_meetings", "get_transcript", "search_meetings", "get_recent_meetings"],
                        "description": "The action to perform",
                    },
                    "meeting_title": {
                        "type": "string",
                        "description": "Title of the meeting (for get_transcript). Can be exact or partial match.",
                    },
                    "meeting_date": {
                        "type": "string",
                        "description": "Date of the meeting in ISO format (YYYY-MM-DD) or relative terms like 'today', 'yesterday' (for get_transcript). Optional, can be combined with meeting_title.",
                    },
                    "query": {
                        "type": "string",
                        "description": "Search query string (required for search_meetings)",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results to return",
                        "default": 10,
                    },
                    "days": {
                        "type": "integer",
                        "description": "Number of days to look back (for get_recent_meetings)",
                        "default": 7,
                    },
                },
                "required": ["action"],
            },
        }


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
        meeting_id: str,
        include_segments: bool = False,
    ) -> Dict[str, Any]:
        """
        Get the full transcript for a specific meeting.
        
        Args:
            meeting_id: UUID of the meeting
            include_segments: If True, include individual transcript segments
        
        Returns:
            Dict with success status and meeting transcript data
        """
        self._check_permission("get_meeting_transcript")
        
        logger.info(f"Getting transcript for meeting {meeting_id}")
        
        try:
            # Lazy import to avoid circular dependency during app loading
            from meeting_transcription.models import Meeting
            
            meeting = Meeting.objects.for_tenant(self.tenant).get(id=meeting_id)
            
            result = {
                'success': True,
                'meeting': {
                    'id': str(meeting.id),
                    'title': meeting.title,
                    'started_at': meeting.started_at.isoformat() if meeting.started_at else None,
                    'ended_at': meeting.ended_at.isoformat() if meeting.ended_at else None,
                    'transcript': meeting.final_transcript or '',
                    'transcript_length': len(meeting.final_transcript) if meeting.final_transcript else 0,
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
            # Check if it's a DoesNotExist error
            from django.core.exceptions import ObjectDoesNotExist
            if isinstance(e, ObjectDoesNotExist):
                logger.warning(f"Meeting {meeting_id} not found for tenant {self.tenant.id}")
                return {
                    'success': False,
                    'error': f'Meeting {meeting_id} not found',
                }
            # Re-raise if it's a different exception
            logger.error(f"Error getting meeting transcript: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
            }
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
                    "meeting_id": {
                        "type": "string",
                        "description": "UUID of the meeting (required for get_transcript)",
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


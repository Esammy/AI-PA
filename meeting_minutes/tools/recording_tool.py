"""
Recording Tool - Tool for controlling meeting recordings via BossChatAgent.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from tools.base_tool import BaseTool

logger = logging.getLogger(__name__)


class RecordingTool(BaseTool):
    """Tool for controlling meeting recordings."""
    
    def get_permissions(self) -> Dict[str, List[str]]:
        """Get allowed operations per access level."""
        return {
            "boss": ["start_recording", "stop_recording", "get_status"],
            "public": [],  # Public users cannot control recordings
        }
    
    def start_recording(self, calendar_event_id: str = None) -> Dict[str, Any]:
        """
        Start a new recording session.
        
        Args:
            calendar_event_id: Optional calendar event ID to link recording
        
        Returns:
            Dict with success status and recording info
        """
        self._check_permission("start_recording")
        
        from meeting_minutes.services.recording_service import RecordingService
        
        service = RecordingService(self.tenant)
        result = service.start_recording(
            calendar_event_id=calendar_event_id,
            started_by="chat"
        )
        
        if result.get("success"):
            return {
                "success": True,
                "message": "🎤 Recording started successfully! You can see the recording status in the Minutes tab.",
                "recording_id": result.get("recording_id"),
                "status": result.get("status"),
            }
        else:
            return {
                "success": False,
                "message": f"❌ Failed to start recording: {result.get('error', 'Unknown error')}",
                "error": result.get("error"),
            }
    
    def stop_recording(self, recording_id: str = None) -> Dict[str, Any]:
        """
        Stop an active recording session.
        
        Args:
            recording_id: Optional recording ID (stops active recording if not provided)
        
        Returns:
            Dict with success status and recording info
        """
        self._check_permission("stop_recording")
        
        from meeting_minutes.services.recording_service import RecordingService
        
        service = RecordingService(self.tenant)
        result = service.stop_recording(recording_id=recording_id)
        
        if result.get("success"):
            duration = result.get("duration_seconds", 0)
            duration_min = duration // 60
            duration_sec = duration % 60
            duration_str = f"{duration_min}m {duration_sec}s" if duration_min > 0 else f"{duration_sec}s"
            
            return {
                "success": True,
                "message": (
                    f"⏹ Recording stopped successfully! "
                    f"Duration: {duration_str}. "
                    f"Transcription and minutes generation are now in progress. "
                    f"You can track the progress in the Minutes tab."
                ),
                "recording_id": result.get("recording_id"),
                "duration_seconds": duration,
            }
        else:
            return {
                "success": False,
                "message": f"❌ Failed to stop recording: {result.get('error', 'Unknown error')}",
                "error": result.get("error"),
            }
    
    def get_recording_status(self, recording_id: str = None) -> Dict[str, Any]:
        """
        Get current recording status.
        
        Args:
            recording_id: Optional recording ID (gets active recording if not provided)
        
        Returns:
            Dict with recording status
        """
        self._check_permission("get_status")
        
        from meeting_minutes.services.recording_service import RecordingService
        
        service = RecordingService(self.tenant)
        result = service.get_status(recording_id=recording_id)
        
        if result.get("success"):
            status = result.get("status")
            processing = result.get("processing", {})
            
            if status == "recording":
                message = "🎤 Recording is in progress..."
            elif status == "processing":
                progress = processing.get("progress_percentage", 0)
                step = processing.get("current_step", "processing")
                message = f"⏳ Processing: {step} ({progress}%)"
            elif status == "transcribed":
                message = "✅ Minutes are ready! Check the Minutes tab to download."
            else:
                message = f"Status: {status}"
            
            return {
                "success": True,
                "message": message,
                "status": status,
                "processing": processing,
                "minutes_ready": result.get("minutes_ready", False),
            }
        else:
            return {
                "success": False,
                "message": f"❌ {result.get('error', 'Unknown error')}",
                "error": result.get("error"),
            }


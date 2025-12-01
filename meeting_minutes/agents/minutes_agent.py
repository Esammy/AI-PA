"""
Minutes Agent - Agent for generating structured meeting minutes.
"""
from __future__ import annotations

from typing import Any, Dict

from agents.base_agent import BaseAgent
from meeting_minutes.models import Transcription, MeetingRecording
from meeting_minutes.services.minutes_generator import MinutesGenerator


class MinutesAgent(BaseAgent):
    """Agent for generating structured meeting minutes from transcriptions."""
    
    def execute(self, input_data: Dict[str, Any], context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        Generate minutes from transcription.
        
        Args:
            input_data: {
                "transcription_id": "uuid",  # Optional
                "recording_id": "uuid",      # Optional, uses transcription's recording if not provided
            }
            context: Optional context
        
        Returns:
            Dict with success status and minutes info
        """
        transcription_id = input_data.get("transcription_id")
        recording_id = input_data.get("recording_id")
        
        if not transcription_id and not recording_id:
            return {
                "success": False,
                "error": "Either transcription_id or recording_id is required",
            }
        
        try:
            # Get transcription
            if transcription_id:
                transcription = Transcription.objects.for_tenant(self.tenant).get(
                    id=transcription_id
                )
            else:
                # Get transcription from recording
                recording = MeetingRecording.objects.for_tenant(self.tenant).get(
                    id=recording_id
                )
                transcription = recording.transcription
            
            # Get recording
            recording = transcription.recording
            
            # Generate minutes
            generator = MinutesGenerator(self.tenant)
            minutes = generator.generate_minutes(transcription, recording)
            
            return {
                "success": True,
                "minutes_id": str(minutes.id),
                "recording_id": str(recording.id),
                "message": "Minutes generated successfully",
            }
            
        except Transcription.DoesNotExist:
            return {
                "success": False,
                "error": "Transcription not found",
            }
        except MeetingRecording.DoesNotExist:
            return {
                "success": False,
                "error": "Recording not found",
            }
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error generating minutes: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }


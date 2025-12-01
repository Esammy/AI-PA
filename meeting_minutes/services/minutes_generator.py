"""
Minutes Generator - LLM-based structured minutes generation.
"""
from __future__ import annotations

import json
import logging
from typing import Dict, Any

from django.conf import settings
from django.utils import timezone

from llm.factory import LLMProviderFactory
from meeting_minutes.models import Transcription, MeetingMinutes, MeetingRecording, ProcessingStatus

logger = logging.getLogger(__name__)


class MinutesGenerator:
    """Service for generating structured meeting minutes using LLM."""
    
    def __init__(self, tenant):
        """
        Initialize minutes generator.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
        self.config = getattr(settings, 'MEETING_MINUTES_CONFIG', {})
    
    def generate_minutes(
        self,
        transcription: Transcription,
        recording: MeetingRecording
    ) -> MeetingMinutes:
        """
        Generate structured minutes from transcription.
        
        Args:
            transcription: Transcription instance
            recording: MeetingRecording instance
        
        Returns:
            MeetingMinutes instance
        """
        # Update processing status
        try:
            processing_status = ProcessingStatus.objects.get(recording=recording)
            processing_status.update_progress(
                step="generating_minutes",
                percentage=70,
                message="Analyzing transcription and structuring content...",
            )
        except ProcessingStatus.DoesNotExist:
            pass
        
        # Generate structured minutes
        structured_content = self._generate_structured_content(transcription, recording)
        
        # Extract structured data
        extracted_data = self._extract_structured_data(transcription.raw_text)
        
        # Get LLM provider info (from last generation)
        llm_provider = self.config.get('minutes_llm_provider', 'groq')
        llm_model = self.config.get('minutes_llm_model', 'llama-3.1-8b-instant')
        
        # Create MeetingMinutes
        minutes = MeetingMinutes.objects.create(
            tenant=self.tenant,
            recording=recording,
            transcription=transcription,
            calendar_event=recording.calendar_event,
            structured_content=structured_content,
            format="markdown",
            llm_provider=llm_provider,
            llm_model=llm_model,
            extracted_data=extracted_data,
            generated_at=timezone.now(),
        )
        
        # Update processing status to completed
        try:
            processing_status = ProcessingStatus.objects.get(recording=recording)
            processing_status.update_progress(
                step="completed",
                percentage=100,
                message="Minutes generated successfully!",
            )
        except ProcessingStatus.DoesNotExist:
            pass
        
        logger.info(f"Minutes generated for recording {recording.id}")
        
        return minutes
    
    def _generate_structured_content(
        self,
        transcription: Transcription,
        recording: MeetingRecording
    ) -> str:
        """
        Generate structured minutes content using LLM.
        
        Args:
            transcription: Transcription instance
            recording: MeetingRecording instance
        
        Returns:
            Structured minutes content (Markdown format)
        """
        # Build context
        context_parts = []
        
        if recording.calendar_event:
            context_parts.append(f"Meeting: {recording.calendar_event.title}")
            if recording.calendar_event.description:
                context_parts.append(f"Description: {recording.calendar_event.description}")
        
        context = "\n".join(context_parts) if context_parts else "General meeting"
        
        # Build prompt
        prompt = f"""Generate professional meeting minutes from this transcription.

Meeting Context:
{context}

Recording Duration: {recording.duration_seconds or 'Unknown'} seconds
Word Count: {transcription.word_count} words
Language: {transcription.language_detected}

Transcription:
{transcription.raw_text}

Structure the minutes with the following sections in Markdown format:

1. **Meeting Overview**
   - Date and Time
   - Duration
   - Attendees (if mentioned)
   - Meeting Purpose/Agenda

2. **Agenda Items Discussed**
   - List all topics discussed
   - Include key points for each item

3. **Key Decisions Made**
   - List important decisions
   - Include rationale if mentioned

4. **Action Items**
   - List all action items
   - Include assignees and due dates if mentioned
   - Format as a table if possible

5. **Next Steps**
   - Summarize follow-up actions
   - Include deadlines if mentioned

6. **Summary**
   - Brief executive summary of the meeting

Use clear, professional language. Be concise but comprehensive.
"""
        
        system_prompt = """You are an expert meeting minutes assistant. 
Your task is to transform verbatim meeting transcripts into clear, structured, professional meeting minutes.
Extract key information, organize it logically, and present it in an easy-to-read format.
Focus on actionable items, decisions, and important discussions.
Maintain accuracy while improving readability."""
        
        # Generate using LLM
        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=prompt,
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.3,  # Lower temperature for more consistent output
            )
            
            return response.content.strip()
            
        except Exception as e:
            logger.error(f"Error generating minutes: {e}", exc_info=True)
            # Fallback: return basic formatted transcription
            return f"""# Meeting Minutes

## Overview
Duration: {recording.duration_seconds or 'Unknown'} seconds
Date: {recording.recording_started_at.strftime('%Y-%m-%d %H:%M') if recording.recording_started_at else 'Unknown'}

## Transcription
{transcription.raw_text}
"""
    
    def _extract_structured_data(self, transcript: str) -> Dict[str, Any]:
        """
        Extract structured data (action items, decisions, etc.) using LLM.
        
        Args:
            transcript: Raw transcription text
        
        Returns:
            Dict with extracted structured data
        """
        prompt = f"""Extract structured data from this meeting transcription.

Transcription:
{transcript}

Extract and return as JSON:
{{
    "agenda_items": ["item1", "item2", ...],
    "key_decisions": ["decision1", "decision2", ...],
    "action_items": [
        {{
            "task": "description",
            "assignee": "name or null",
            "due_date": "date or null"
        }}
    ],
    "attendees": ["name1", "name2", ...],
    "next_steps": ["step1", "step2", ...]
}}

Return ONLY valid JSON, no other text.
"""
        
        system_prompt = "You extract structured information from meeting transcripts. Return only valid JSON."
        
        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=prompt,
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.2,  # Very low temperature for structured output
            )
            
            # Parse JSON response
            content = response.content.strip()
            
            # Extract JSON if wrapped in markdown code blocks
            if '```json' in content:
                content = content.split('```json')[1].split('```')[0].strip()
            elif '```' in content:
                content = content.split('```')[1].split('```')[0].strip()
            
            extracted_data = json.loads(content)
            
            # Validate structure
            return {
                'agenda_items': extracted_data.get('agenda_items', []),
                'key_decisions': extracted_data.get('key_decisions', []),
                'action_items': extracted_data.get('action_items', []),
                'attendees': extracted_data.get('attendees', []),
                'next_steps': extracted_data.get('next_steps', []),
            }
            
        except Exception as e:
            logger.warning(f"Error extracting structured data: {e}. Using empty structure.")
            return {
                'agenda_items': [],
                'key_decisions': [],
                'action_items': [],
                'attendees': [],
                'next_steps': [],
            }


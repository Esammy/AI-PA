"""
Meeting Prep Service - Phase 1: AI-Generated Agendas & Prep Notes

Generates intelligent meeting preparation notes and agendas.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict, List

from django.utils import timezone

from llm.factory import LLMProviderFactory
from tenancy.models import CalendarEvent, Contact

logger = logging.getLogger(__name__)


class MeetingPrepService:
    """Generate intelligent meeting prep notes and agendas."""
    
    def __init__(self, tenant):
        self.tenant = tenant
    
    def generate_prep_notes(self, event: CalendarEvent) -> str:
        """
        Generate comprehensive meeting prep notes.
        
        Args:
            event: CalendarEvent to generate prep for
        
        Returns:
            Generated prep notes string
        """
        prep_context = []
        
        # 1. Find previous meetings with same attendees
        previous_meetings = self._find_related_meetings(event, days_back=90)
        if previous_meetings:
            last_meeting = previous_meetings[0]
            prep_context.append(f"Last met: {last_meeting.start_at.strftime('%B %d, %Y')}")
            if last_meeting.action_items:
                pending_items = [
                    item for item in last_meeting.action_items
                    if item.get('status') != 'completed'
                ]
                if pending_items:
                    prep_context.append(f"Pending action items from last meeting: {len(pending_items)}")
                    for item in pending_items[:3]:  # Top 3
                        prep_context.append(f"  - {item.get('task', 'N/A')}")
        
        # 2. Analyze meeting purpose and generate agenda
        if event.purpose:
            agenda = self._generate_agenda_with_llm(event.purpose, previous_meetings)
            event.ai_generated_agenda = agenda
            event.save(update_fields=['ai_generated_agenda'])
        
        # 3. Get contact context
        for attendee in (event.attendees or []):
            attendee_email = attendee.get('email') if isinstance(attendee, dict) else None
            if attendee_email:
                contact = Contact.objects.filter(
                    tenant=self.tenant,
                    email=attendee_email
                ).first()
                if contact and contact.last_discussion_summary:
                    contact_name = contact.first_name or contact.email
                    prep_context.append(f"With {contact_name}: {contact.last_discussion_summary[:150]}...")
        
        # 4. Generate comprehensive prep notes
        prep_notes = self._compile_prep_notes_with_llm(
            event=event,
            context=prep_context,
            previous_meetings=previous_meetings
        )
        
        event.meeting_prep_notes = prep_notes
        event.save(update_fields=['meeting_prep_notes'])
        
        return prep_notes
    
    def _find_related_meetings(
        self,
        event: CalendarEvent,
        days_back: int = 90
    ) -> List[CalendarEvent]:
        """Find previous meetings with same attendees."""
        if not event.attendees:
            return []
        
        # Extract attendee emails
        attendee_emails = set()
        for attendee in event.attendees:
            if isinstance(attendee, dict):
                email = attendee.get('email')
                if email:
                    attendee_emails.add(email.lower())
        
        if not attendee_emails:
            return []
        
        # Find previous meetings with overlapping attendees
        cutoff_date = event.start_at - timedelta(days=days_back)
        
        previous_events = CalendarEvent.objects.filter(
            tenant=self.tenant,
            start_at__gte=cutoff_date,
            start_at__lt=event.start_at,
            status=CalendarEvent.STATUS_SCHEDULED
        ).order_by('-start_at')
        
        # Filter to only those with matching attendees
        related_meetings = []
        for prev_event in previous_events:
            prev_emails = set()
            for attendee in (prev_event.attendees or []):
                if isinstance(attendee, dict):
                    email = attendee.get('email')
                    if email:
                        prev_emails.add(email.lower())
            
            # Check if there's overlap
            if attendee_emails & prev_emails:  # Set intersection
                related_meetings.append(prev_event)
        
        return related_meetings[:5]  # Return top 5 most recent
    
    def _generate_agenda_with_llm(
        self,
        purpose: str,
        previous_meetings: List[CalendarEvent]
    ) -> str:
        """Use LLM to generate structured agenda."""
        context = ""
        if previous_meetings:
            prev_purposes = [m.purpose or m.title for m in previous_meetings[:3] if m.purpose or m.title]
            if prev_purposes:
                context = f"Previous meetings covered: {', '.join(prev_purposes)}"
        
        prompt = f"""Generate a structured meeting agenda for:
Purpose: {purpose}
{context}

Create a professional agenda with:
1. Opening (5 min)
2. Main discussion points (with time allocations)
3. Action items review (if applicable)
4. Next steps (5 min)

Format as a clear, actionable agenda. Keep it concise but comprehensive."""
        
        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=prompt,
                tenant=self.tenant,
                system_prompt="You are an executive assistant creating meeting agendas. Be concise and actionable.",
                temperature=0.7
            )
            
            return response.content.strip()
        except Exception as e:
            logger.error(f"Failed to generate agenda: {e}", exc_info=True)
            return f"Meeting Agenda:\n\n1. Opening (5 min)\n2. Discussion: {purpose}\n3. Action items\n4. Next steps (5 min)"
    
    def _compile_prep_notes_with_llm(
        self,
        event: CalendarEvent,
        context: List[str],
        previous_meetings: List[CalendarEvent]
    ) -> str:
        """Compile comprehensive prep notes using LLM."""
        
        context_text = "\n".join(context) if context else "No previous context available."
        
        # Build previous meeting summary
        prev_meeting_summary = ""
        if previous_meetings:
            prev_meeting_summary = "\nPrevious meetings:\n"
            for prev in previous_meetings[:3]:
                prev_meeting_summary += f"- {prev.start_at.strftime('%B %d')}: {prev.purpose or prev.title}\n"
                if prev.action_items:
                    pending = [item for item in prev.action_items if item.get('status') != 'completed']
                    if pending:
                        prev_meeting_summary += f"  Pending: {pending[0].get('task', 'N/A')}\n"
        
        prompt = f"""Generate meeting preparation notes for:

Meeting: {event.title}
Date: {event.start_at.strftime('%A, %B %d at %I:%M %p')}
Purpose: {event.purpose or 'General discussion'}

Context:
{context_text}
{prev_meeting_summary}

Create concise, actionable prep notes that:
1. Highlight key discussion points
2. Reference any pending items from previous meetings
3. Suggest questions to ask
4. Note any important context

Keep it under 200 words and make it scannable."""
        
        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=prompt,
                tenant=self.tenant,
                system_prompt="You are an executive assistant creating meeting prep notes. Be concise and actionable.",
                temperature=0.7
            )
            
            return response.content.strip()
        except Exception as e:
            logger.error(f"Failed to generate prep notes: {e}", exc_info=True)
            return f"Meeting Prep:\n\nPurpose: {event.purpose or event.title}\n\nKey points to discuss:\n- Review agenda\n- Address action items\n- Plan next steps"



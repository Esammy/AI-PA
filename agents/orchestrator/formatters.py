"""
Response formatters for orchestrator.

Handles formatting of orchestrator responses for different channels.
"""
import logging
from datetime import datetime
from typing import Dict, Optional

logger = logging.getLogger(__name__)


class ResponseFormatter:
    """Formats orchestrator responses for end users."""
    
    @staticmethod
    def format_chat_response(final_state: Dict, conversation_id: Optional[str] = None) -> Optional[str]:
        """
        Generate a final chat response to inform the user about the booking result.
        
        Args:
            final_state: Final state from orchestrator execution
            conversation_id: Optional conversation ID to continue the conversation
            
        Returns:
            User-friendly response message or None
        """
        try:
            agent_results = final_state.get("agent_results", {})
            calendar_result = agent_results.get("calendar_agent", {}) or agent_results.get("calendar", {})
            email_result = agent_results.get("email_agent", {}) or agent_results.get("email", {})
            
            # Check if meeting was booked successfully
            meeting_booked = calendar_result.get("success", False)
            meeting_details = calendar_result.get("meeting_details", {})
            
            # Check if availability was checked but no slots available
            if calendar_result.get("suggest_alternatives"):
                return ResponseFormatter._format_availability_check_response(calendar_result)
            
            if meeting_booked and meeting_details:
                return ResponseFormatter._format_booking_success_response(
                    meeting_details, 
                    email_result,
                    conversation_id
                )
            else:
                return ResponseFormatter._format_booking_failure_response(
                    calendar_result,
                    conversation_id
                )
                
        except Exception as e:
            logger.error(f"Failed to generate final chat response: {e}", exc_info=True)
            return None
    
    @staticmethod
    def _format_availability_check_response(calendar_result: Dict) -> str:
        """Format response when checking availability with no slots available."""
        available_slots = calendar_result.get("available_slots", [])
        message = "I checked your calendar, but unfortunately the time slots you requested are not available.\n\n"
        message += "📅 Availability Check Results:\n"
        
        for slot in available_slots:
            time_display = slot.get("formatted_time") or slot.get("time", "Unknown time")
            if slot.get("available") is False:
                message += f"- {time_display}: ❌ Busy (already has a meeting)\n"
            elif slot.get("available") is True:
                message += f"- {time_display}: ✅ Available\n"
            else:
                message += f"- {time_display}: ❓ Could not check\n"
        
        message += "\nPlease choose a different time, or I can suggest some available slots for you."
        return message
    
    @staticmethod
    def _format_booking_success_response(
        meeting_details: Dict,
        email_result: Dict,
        conversation_id: Optional[str] = None
    ) -> str:
        """Format response for successful booking."""
        contact_name = meeting_details.get("contact_name", "you")
        
        # Use formatted time if available, otherwise parse from ISO string
        formatted_time = meeting_details.get("formatted_start_time")
        if not formatted_time:
            start_time = meeting_details.get("start_time", "")
            try:
                if start_time:
                    dt = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
                    formatted_time = dt.strftime("%A, %B %d at %I:%M %p")
            except:
                formatted_time = start_time
        
        title = meeting_details.get("title", "Meeting")
        
        # Build success message
        message = f"Great news, {contact_name}! Your meeting has been successfully booked.\n\n"
        message += f"📅 Meeting Details:\n"
        message += f"- Title: {title}\n"
        message += f"- Date & Time: {formatted_time}\n"
        
        # Add email status
        if email_result.get("success"):
            message += f"\n✅ A confirmation email has been sent to your email address."
        else:
            message += f"\n⚠️ Note: We couldn't send a confirmation email, but your meeting is confirmed in the calendar."
        
        message += f"\n\nWe look forward to meeting with you!"
        
        return message
    
    @staticmethod
    def _format_booking_failure_response(
        calendar_result: Dict,
        conversation_id: Optional[str] = None
    ) -> str:
        """Format response for failed booking."""
        error = calendar_result.get("error", "Unknown error")
        message = f"I'm sorry, but I wasn't able to book your meeting. {error}\n\n"
        message += "Please try again or contact support if the issue persists."
        return message
    
    @staticmethod
    def format_availability_response(available_slots: list) -> Optional[str]:
        """
        Format availability check response.
        
        Args:
            available_slots: List of slot dictionaries with availability info
        
        Returns:
            Formatted string or None
        """
        if not available_slots:
            return None
        
        lines = ["\n\n📅 Availability Check:\n"]
        for slot in available_slots:
            time_display = slot.get("formatted_time") or slot.get("time", "Unknown time")
            if slot.get("available") is True:
                status = "✅ Available"
            elif slot.get("available") is False:
                status = "❌ Busy (already booked)"
            else:
                status = "❓ Could not verify"
            lines.append(f"- {time_display}: {status}\n")
        
        return "".join(lines)


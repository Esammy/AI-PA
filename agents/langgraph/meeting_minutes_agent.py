"""
Meeting Minutes Agent - Retrieves and extracts information from meeting transcripts.

Wraps MeetingTool and uses LLM for structured extraction.
"""
from __future__ import annotations

import logging
from typing import Dict, Any

from llm.factory import LLMProviderFactory
from .state import BossChatState, add_error_to_state, add_tool_result
from .monitoring import track_agent_execution, log_tool_execution

logger = logging.getLogger(__name__)


class MeetingMinutesAgent:
    """
    Meeting Minutes Agent for transcript retrieval and extraction.
    
    Responsibilities:
    - Retrieve meeting transcripts by title/date
    - Extract structured information (action items, decisions, attendees, etc.)
    - Summarize meeting content
    """
    
    def __init__(self, tenant):
        """
        Initialize meeting minutes agent.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
        self.meeting_tool = None  # Will be initialized lazily
    
    def _get_meeting_tool(self):
        """Lazy initialization of MeetingTool."""
        if self.meeting_tool is None:
            from tools.meeting_tool import MeetingTool
            from tools.base_tool import BaseTool
            self.meeting_tool = MeetingTool(tenant=self.tenant, access_level=BaseTool.ACCESS_BOSS)
        return self.meeting_tool
    
    def run(self, state: BossChatState) -> BossChatState:
        """
        Execute meeting minutes agent.
        
        Args:
            state: Current state
        
        Returns:
            Updated state with meeting_minutes output
        """
        user_message = state.get("user_message", "")
        
        logger.info(f"Meeting minutes agent processing: {user_message[:100]}...")
        
        # Get metrics from state if available
        metrics = state.get("metadata", {}).get("metrics")
        
        try:
            # Track execution time
            if metrics:
                exec_context = track_agent_execution(metrics, "meeting_minutes_agent", state)
            else:
                from contextlib import nullcontext
                exec_context = nullcontext()
            
            with exec_context:
                # Check if this is actually a transcript request
                # If user just says "thank you", "okay", etc., don't try to retrieve transcript
                msg_lower = user_message.lower().strip()
                is_transcript_request = any(kw in msg_lower for kw in [
                    "transcript", "minutes", "meeting", "show", "content", "contents",
                    "what was", "what's in", "help with", "read", "display", "get"
                ])
                
                # If no transcript-related keywords and no meeting mentioned, this might be a misrouting
                # Check if there's a meeting identifier in the message
                meeting_info = self._extract_meeting_info(user_message)
                has_meeting_identifier = meeting_info.get("meeting_title") or meeting_info.get("meeting_date")
                
                if not is_transcript_request and not has_meeting_identifier:
                    # This doesn't seem to be a transcript request - return gracefully
                    logger.info(f"Meeting minutes agent: No transcript request detected in '{user_message}', returning empty response")
                    state["agent_outputs"]["meeting_minutes"] = {
                        "status": "skipped",
                        "response": "",  # Empty response - let general_agent or responder handle it
                        "reason": "No transcript request detected",
                    }
                    return state
                
                # Extract meeting identifier from message
                # Retrieve transcript
                transcript_result = self._retrieve_transcript(meeting_info)
                
                if not transcript_result.get("success"):
                    # If transcript not found, generate a helpful response
                    error_msg = transcript_result.get("error", "Meeting not found")
                    response = f"I couldn't find a meeting transcript matching your request. {error_msg}"
                    
                    state["agent_outputs"]["meeting_minutes"] = {
                        "status": "failed",
                        "response": response,
                        "error": error_msg,
                    }
                    if metrics:
                        log_tool_execution(metrics, "meeting_minutes_agent", "MeetingTool", "get_transcript", False, error=error_msg)
                    return state
                
                # Generate natural language response based on user query and transcript
                response = self._generate_response(
                    user_message,
                    transcript_result.get("transcript", ""),
                    transcript_result.get("meeting_title", ""),
                    state.get("conversation_history", [])
                )
                
                # Update state with response (don't expose raw transcript)
                state["agent_outputs"]["meeting_minutes"] = {
                    "status": "success",
                    "response": response,
                    "meeting_id": transcript_result.get("meeting_id"),
                    "meeting_title": transcript_result.get("meeting_title", ""),
                }
                
                # Don't add tool result for meeting transcripts - the response already contains the content
                # Tool results are for structured data that needs special rendering (calendar events, availability, etc.)
                # Meeting transcripts are already formatted in the response, so no need for tool_result
                
                # Log tool execution
                if metrics:
                    log_tool_execution(metrics, "meeting_minutes_agent", "MeetingTool", "get_transcript", True)
                
                logger.info("Meeting minutes agent completed successfully")
            
            return state
        
        except Exception as e:
            logger.error(f"Meeting minutes agent error: {e}", exc_info=True)
            if metrics:
                metrics.log_error("meeting_minutes_agent", "execution_error", str(e), {"exception": e})
            state = add_error_to_state(state, "meeting_minutes_agent", str(e), "execution_error")
            state["agent_outputs"]["meeting_minutes"] = {
                "status": "failed",
                "error": str(e),
            }
            return state
    
    def _extract_meeting_info(self, user_message: str) -> Dict[str, Any]:
        """
        Extract meeting identifier (title/date) from user message using LLM.
        
        Args:
            user_message: User's message
        
        Returns:
            Dict with meeting_title and/or meeting_date
        """
        system_prompt = """You are a data extraction assistant for meeting transcript retrieval.

Extract meeting identifier information from the user's message.

Return ONLY valid JSON with these fields:
{
  "meeting_title": "Meeting title or null",
  "meeting_date": "Date string (e.g., '2024-03-15', 'yesterday', 'today', 'Monday') or null"
}

CRITICAL RULES:
1. Extract meeting title if mentioned (e.g., "standup", "team meeting", "project review")
2. Extract date if mentioned (e.g., "yesterday", "today", "Monday", "2024-03-15")
3. If no specific meeting is mentioned, return null for both fields
4. Be flexible with date formats - accept relative dates like "yesterday", "today", "last Monday"

Respond with ONLY the JSON object, no markdown, no explanation."""

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"User message: {user_message}\n\nExtract meeting identifier:",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.1,
            )
            
            import json
            import re
            
            content = response.content.strip()
            if content.startswith("```"):
                content = re.sub(r"```(?:json)?\n?", "", content).strip()
                content = re.sub(r"```\s*$", "", content).strip()
            
            extracted = json.loads(content)
            extracted.setdefault("meeting_title", None)
            extracted.setdefault("meeting_date", None)
            
            return extracted
        except Exception as e:
            logger.error(f"Failed to extract meeting info: {e}", exc_info=True)
            return {
                "meeting_title": None,
                "meeting_date": None,
            }
    
    def _retrieve_transcript(self, meeting_info: Dict[str, Any]) -> Dict[str, Any]:
        """
        Retrieve meeting transcript using MeetingTool.
        
        Args:
            meeting_info: Dict with meeting_title and/or meeting_date
        
        Returns:
            Transcript result
        """
        meeting_tool = self._get_meeting_tool()
        
        try:
            result = meeting_tool.get_meeting_transcript(
                meeting_title=meeting_info.get("meeting_title"),
                meeting_date=meeting_info.get("meeting_date"),
            )
            
            if result.get("success"):
                meeting = result.get("meeting", {})
                # Store transcript internally - don't expose in return
                transcript_text = meeting.get("transcript", "")
                return {
                    "success": True,
                    "meeting_id": meeting.get("id"),
                    "meeting_title": meeting.get("title", ""),
                    "transcript": transcript_text,  # Internal use only
                }
            else:
                return {
                    "success": False,
                    "error": result.get("error", "Meeting not found"),
                }
        
        except Exception as e:
            logger.error(f"Failed to retrieve transcript: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }
    
    def _generate_response(
        self,
        user_message: str,
        transcript: str,
        meeting_title: str,
        conversation_history: list,
    ) -> str:
        """
        Generate natural language response based on user query and transcript.
        
        The agent uses its own reasoning to determine what the user wants:
        - Full transcript content
        - Summary
        - Action items
        - Key decisions
        - Specific information
        
        Args:
            user_message: User's query
            transcript: Meeting transcript text
            meeting_title: Title of the meeting
            conversation_history: Conversation history for context
        
        Returns:
            Natural language response
        """
        if not transcript or not transcript.strip():
            return f"I found the meeting '{meeting_title}' but it doesn't have any transcript content available yet."
        
        # Build conversation context
        context_lines = []
        for msg in conversation_history[-3:]:  # Last 3 messages for context
            role = msg.get("role", "user").title()
            content = msg.get("content", "")
            context_lines.append(f"{role}: {content}")
        context_lines.append(f"User: {user_message}")
        conversation_context = "\n".join(context_lines)
        
        # Build system prompt
        boss_name = self.tenant.name or "Boss"
        system_prompt = f"""You are {boss_name}'s meeting assistant. You have access to meeting transcripts and can provide information about them.

CRITICAL RULES:
1. When user asks to "help with contents", "show contents", "see contents", "what's in it", "read it", or similar - SHOW THE FULL TRANSCRIPT CONTENT. Don't analyze or describe it - show the actual text.
2. When user asks for a "summary" or "summarize" - provide a brief summary.
3. When user asks for "action items", "decisions", "key points" - extract and list those.
4. When user asks a specific question about the content - answer based on the transcript.
5. If the user's intent is unclear but they mention "contents" or "content" - default to showing the full transcript.

Your capabilities:
- Show full transcript content verbatim when requested (most common request)
- Provide summaries when explicitly asked
- Extract and present action items, decisions, key points when requested
- Answer specific questions about the meeting content

IMPORTANT: If the user wants to see the transcript contents, show the actual transcript text. Don't describe what's in it - show it.

Be natural, clear, and helpful. When showing transcript content, present it clearly."""

        # Prepare transcript for context (limit length to avoid token limits)
        transcript_preview = transcript
        if len(transcript) > 8000:  # Keep reasonable context size
            transcript_preview = transcript[:8000] + "\n[... transcript continues ...]"
        
        try:
            # Determine user intent more explicitly
            user_msg_lower = user_message.lower()
            wants_content = any(kw in user_msg_lower for kw in [
                "help with", "show", "see", "content", "contents", "what's in", 
                "what is in", "read", "display", "give me", "get me"
            ])
            wants_summary = any(kw in user_msg_lower for kw in ["summary", "summarize", "brief", "overview"])
            wants_actions = any(kw in user_msg_lower for kw in ["action", "task", "todo"])
            wants_decisions = any(kw in user_msg_lower for kw in ["decision", "decide", "conclusion"])
            
            # Build intent guidance
            intent_guidance = ""
            if wants_content and not (wants_summary or wants_actions or wants_decisions):
                # User wants to see the transcript content - show it verbatim
                intent_guidance = f"\n\nCRITICAL: USER WANTS TO SEE THE TRANSCRIPT CONTENT. Show the FULL transcript text below verbatim. Don't analyze, describe, or interpret it - just show the actual transcript content as-is.\n\nHere is the full transcript:\n\n{transcript_preview}"
            elif wants_summary:
                intent_guidance = "\n\nUSER WANTS A SUMMARY. Provide a concise summary of the meeting."
            elif wants_actions:
                intent_guidance = "\n\nUSER WANTS ACTION ITEMS. Extract and list action items from the transcript."
            elif wants_decisions:
                intent_guidance = "\n\nUSER WANTS DECISIONS. Extract and list key decisions from the transcript."
            else:
                # Default: if user says "help with contents" or similar, show the transcript
                if "help" in user_msg_lower and "content" in user_msg_lower:
                    intent_guidance = f"\n\nUSER WANTS TO SEE THE TRANSCRIPT CONTENT. Show the FULL transcript text below verbatim:\n\n{transcript_preview}"
            
            # If user wants content, include full transcript in prompt (not just preview)
            if wants_content and not (wants_summary or wants_actions or wants_decisions):
                # Include full transcript for content requests
                full_transcript = transcript if len(transcript) <= 12000 else transcript[:12000] + "\n[... transcript continues ...]"
                prompt_transcript = full_transcript
            else:
                prompt_transcript = transcript_preview
            
            response = LLMProviderFactory.generate_with_tracking(
                prompt=f"""User query: {user_message}

Meeting: {meeting_title}

Conversation context:
{conversation_context}

Meeting transcript:
{prompt_transcript}
{intent_guidance}

Based on the user's query, provide a helpful response. Follow the intent guidance above.""",
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=0.3,
            )
            
            return response.content.strip()
        
        except Exception as e:
            logger.error(f"Failed to generate response: {e}", exc_info=True)
            return f"I found the meeting transcript for '{meeting_title}', but encountered an error processing it. Please try again."



"""
State schema and management for LangGraph Boss Chat workflow.

Defines the state structure, validation, and initialization functions.
"""
from __future__ import annotations

import logging
from typing import TypedDict, List, Dict, Any, Optional
from datetime import datetime

from django.utils import timezone as django_timezone
from tenancy.models import Conversation

logger = logging.getLogger(__name__)


class BossChatState(TypedDict, total=False):
    """
    State schema for LangGraph Boss Chat workflow.
    
    All fields are optional to allow incremental state updates.
    """
    # User input
    user_message: str
    
    # Conversation context
    conversation_history: List[Dict[str, str]]  # Last 10-15 messages
    conversation_id: Optional[str]
    
    # Orchestration
    intent: Optional[str]  # Detected by orchestrator_agent
    next_agents: List[str]  # Agents to execute in sequence
    
    # Agent outputs
    agent_outputs: Dict[str, Any]
    
    # Tool results (aggregated from all agents)
    tool_results: List[Dict[str, Any]]
    
    # Final response
    final_response: Optional[str]
    
    # Error tracking
    errors: List[Dict[str, Any]]
    
    # Metadata
    metadata: Dict[str, Any]


def initialize_state(
    user_message: str,
    conversation_id: Optional[str] = None,
    tenant=None,
) -> BossChatState:
    """
    Initialize state from user input and conversation.
    
    Args:
        user_message: User's message
        conversation_id: Optional conversation ID
        tenant: Tenant instance
    
    Returns:
        Initialized BossChatState
    """
    state: BossChatState = {
        "user_message": user_message,
        "conversation_history": [],
        "conversation_id": conversation_id,
        "intent": None,
        "next_agents": [],
        "agent_outputs": {
            "calendar_meeting": {},
            "meeting_minutes": {},
            "message": {},
            "general": {},
        },
        "tool_results": [],
        "final_response": None,
        "errors": [],
        "metadata": {
            "tenant_id": str(tenant.id) if tenant else None,
            "user_timezone": tenant.get_timezone().zone if tenant and hasattr(tenant, "get_timezone") else "Africa/Lagos",
            "timestamp": django_timezone.now().isoformat(),
        },
    }
    
    # Load conversation history if conversation_id provided
    if conversation_id and tenant:
        try:
            conversation = Conversation.objects.for_tenant(tenant).get(
                id=conversation_id
            )
            
            # Load last 10-15 messages
            if hasattr(conversation, "messages") and conversation.messages:
                messages = conversation.messages[-15:]  # Last 15 messages
                state["conversation_history"] = [
                    {
                        "role": msg.get("role", "user"),
                        "content": msg.get("content", ""),
                    }
                    for msg in messages
                    if msg.get("content")
                ]
            else:
                # Fallback: parse transcript
                transcript = (conversation.transcript or "").strip()
                if transcript:
                    messages = []
                    for part in transcript.split("\n\n")[-15:]:
                        part = part.strip()
                        if part.startswith("User:"):
                            content = part[5:].strip()
                            if content:
                                messages.append({"role": "user", "content": content})
                        elif part.startswith("Assistant:"):
                            content = part[10:].strip()
                            if content:
                                messages.append({"role": "assistant", "content": content})
                    state["conversation_history"] = messages
            
            logger.debug(
                f"Loaded {len(state['conversation_history'])} messages from conversation {conversation_id}"
            )
        except Conversation.DoesNotExist:
            logger.warning(f"Conversation {conversation_id} not found, starting new conversation")
        except Exception as e:
            logger.error(f"Failed to load conversation history: {e}", exc_info=True)
    
    return state


def validate_state(state: BossChatState) -> bool:
    """
    Validate state structure and required fields.
    
    Args:
        state: State to validate
    
    Returns:
        True if valid, False otherwise
    """
    if not isinstance(state, dict):
        logger.error("State must be a dictionary")
        return False
    
    # Check required fields
    required_fields = ["user_message", "agent_outputs", "metadata"]
    for field in required_fields:
        if field not in state:
            logger.error(f"Missing required field: {field}")
            return False
    
    # Validate agent_outputs structure
    if not isinstance(state.get("agent_outputs"), dict):
        logger.error("agent_outputs must be a dictionary")
        return False
    
    # Validate metadata
    if not isinstance(state.get("metadata"), dict):
        logger.error("metadata must be a dictionary")
        return False
    
    # Validate conversation_history
    if "conversation_history" in state:
        if not isinstance(state["conversation_history"], list):
            logger.error("conversation_history must be a list")
            return False
        
        for msg in state["conversation_history"]:
            if not isinstance(msg, dict):
                logger.error("conversation_history items must be dictionaries")
                return False
            if "role" not in msg or "content" not in msg:
                logger.error("conversation_history items must have 'role' and 'content'")
                return False
    
    return True


def update_state_metadata(state: BossChatState, **kwargs) -> BossChatState:
    """
    Update metadata in state.
    
    Args:
        state: Current state
        **kwargs: Metadata fields to update
    
    Returns:
        Updated state
    """
    if "metadata" not in state:
        state["metadata"] = {}
    
    state["metadata"].update(kwargs)
    return state


def add_error_to_state(
    state: BossChatState,
    agent: str,
    error: str,
    error_type: str = "unknown",
) -> BossChatState:
    """
    Add error to state's error list.
    
    Args:
        state: Current state
        agent: Agent name that encountered error
        error: Error message
        error_type: Type of error (e.g., "tool_error", "llm_error", "validation_error")
    
    Returns:
        Updated state
    """
    if "errors" not in state:
        state["errors"] = []
    
    state["errors"].append({
        "agent": agent,
        "error": error,
        "error_type": error_type,
        "timestamp": django_timezone.now().isoformat(),
    })
    
    logger.error(f"Error in {agent}: {error}")
    return state


def add_tool_result(state: BossChatState, tool_name: str, result: Dict[str, Any]) -> BossChatState:
    """
    Add tool result to state's tool_results list.
    
    Args:
        state: Current state
        tool_name: Name of the tool
        result: Tool execution result
    
    Returns:
        Updated state
    """
    if "tool_results" not in state:
        state["tool_results"] = []
    
    state["tool_results"].append({
        "tool": tool_name,
        "result": result,
        "timestamp": django_timezone.now().isoformat(),
    })
    
    return state




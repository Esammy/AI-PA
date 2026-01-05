# LangGraph Boss Chat Architecture

## Overview

The Boss Chat system uses a **LangGraph-based multi-agent architecture** with 6 specialized AI agents working together to handle executive interactions. This replaces the previous coordinator-based architecture with a more flexible, stateful workflow system.

## Architecture Diagram

```
User Message
    ↓
Orchestrator Agent (Intent Classification)
    ↓
[Conditional Routing]
    ├─→ Calendar Meeting Agent (CRUD operations)
    │       ↓
    │   [If booking/update/delete succeeds]
    │       ↓
    │   Message Agent (Send invitations/notifications)
    │       ↓
    ├─→ Meeting Minutes Agent (Transcript retrieval & extraction)
    │       ↓
    ├─→ Message Agent (Standalone emails)
    │       ↓
    └─→ General Agent (Greetings, small talk)
            ↓
    Responder Agent (Synthesize final response)
    ↓
User Response
```

## State Management

The workflow uses a shared `BossChatState` TypedDict that flows through all agents:

```python
class BossChatState(TypedDict, total=False):
    user_message: str                    # Original user message
    conversation_history: List[Dict]      # Last 10-15 messages
    conversation_id: Optional[str]        # Conversation UUID
    intent: Optional[str]                 # Classified intent
    next_agents: List[str]               # Agents to execute
    agent_outputs: Dict[str, Any]        # Outputs from each agent
    tool_results: List[Dict]            # Tool execution results
    final_response: Optional[str]        # Final synthesized response
    errors: List[Dict]                   # Error tracking
    metadata: Dict[str, Any]             # Execution metadata
```

## Agents

### 1. Orchestrator Agent

**Purpose**: Classifies user intent and routes to appropriate specialized agents.

**Responsibilities**:
- Analyze user message and conversation history
- Classify intent using LLM (with keyword fallback)
- Determine which agent(s) should handle the request
- Set `intent` and `next_agents` in state

**Intents**:
- `calendar_query` → `calendar_meeting_agent`
- `book_meeting` → `calendar_meeting_agent`
- `update_meeting` → `calendar_meeting_agent`
- `delete_meeting` → `calendar_meeting_agent`
- `meeting_transcript` → `meeting_minutes_agent`
- `send_email` → `message_agent`
- `greeting` → `general_agent`
- `general` → `general_agent`

**Fallback**: If LLM classification fails, uses keyword-based classification.

### 2. Calendar Meeting Agent

**Purpose**: Handles all calendar CRUD operations.

**Responsibilities**:
- List calendar events (today, tomorrow, week, date range)
- Check availability for specific times
- Book new events (with automatic invitation flag)
- Update existing events (with automatic notification flag)
- Delete events (with automatic cancellation flag)

**Operations**:
- `list`: List events for a time period
- `check_availability`: Check if specific times are available
- `book_event`: Create new calendar event
- `update`: Modify existing event
- `delete`: Remove event

**Output Flags**:
- `needs_invitation`: Set to `True` when booking succeeds
- `needs_update_notification`: Set to `True` when update succeeds
- `needs_cancellation_notification`: Set to `True` when delete succeeds

**Tools**: `CalendarTool`

### 3. Meeting Minutes Agent

**Purpose**: Retrieves and extracts structured information from meeting transcripts.

**Responsibilities**:
- Retrieve meeting transcripts by title/date
- Extract structured data using LLM:
  - Action items
  - Decisions made
  - Attendees
  - Key points
  - Summary

**Note**: Only retrieves transcripts for meetings that were actually minuted.

**Tools**: `MeetingTool`

### 4. Message Agent

**Purpose**: Sends emails and messages to meeting participants.

**Responsibilities**:
- **Standalone emails**: When user explicitly requests to send an email
- **Post-booking invitations**: Automatically sent when meeting is booked successfully
- **Update notifications**: Automatically sent when meeting is updated
- **Cancellation notices**: Automatically sent when meeting is deleted

**Message Types**:
- `invitation`: Meeting invitation after booking
- `update_notification`: Meeting update notification
- `cancellation_notification`: Meeting cancellation notice
- `standalone_email`: User-requested email

**Tools**: `EmailTool`, `WhatsAppTool`

### 5. General Agent

**Purpose**: Handles greetings, small talk, and general queries.

**Responsibilities**:
- Respond to greetings ("Hi", "Hello", "Thanks")
- Answer questions about capabilities
- Engage in friendly conversation
- Provide general assistance

**Escalation**: If unable to handle query, escalates to `responder_agent` with generic message.

**Tools**: None (pure LLM)

### 6. Responder Agent

**Purpose**: Synthesizes the final response to the user.

**Responsibilities**:
- **ONLY agent that communicates back to user**
- Aggregates outputs from all other agents
- Synthesizes natural language response using LLM
- Handles multiple errors gracefully
- Provides fallback responses if synthesis fails

**Important**: All other agents work internally and update state. Only `responder_agent` generates user-facing responses.

**Tools**: None (pure LLM synthesis)

## Workflow Execution

### Sequential Execution

Agents execute sequentially (no parallel execution):
1. Orchestrator classifies intent
2. First agent in `next_agents` executes
3. Conditional routing checks if additional agents needed
4. Message agent executes if needed (post-booking, etc.)
5. Responder agent synthesizes final response

### Conditional Routing

**From Orchestrator**:
- Routes to first agent in `next_agents` list
- Maps agent names to graph nodes

**From Calendar Meeting Agent**:
- If booking/update/delete succeeded → Route to `message_agent`
- Otherwise → Route to `responder_agent`

**From Other Agents**:
- All route directly to `responder_agent`

## State Flow Example

### Example: Booking a Meeting

```python
# Initial State
{
    "user_message": "Book a meeting with John tomorrow at 2pm",
    "conversation_history": [],
    "intent": None,
    "next_agents": [],
    "agent_outputs": {},
    "tool_results": [],
    "final_response": None,
    "errors": [],
    "metadata": {}
}

# After Orchestrator
{
    "intent": "book_meeting",
    "next_agents": ["calendar_meeting_agent"],
    "agent_outputs": {
        "orchestrator": {...}
    }
}

# After Calendar Meeting Agent
{
    "agent_outputs": {
        "calendar_meeting": {
            "action": "book_event",
            "status": "success",
            "needs_invitation": True,
            "attendee_emails": ["john@example.com"],
            ...
        }
    }
}

# After Message Agent (automatic routing)
{
    "agent_outputs": {
        "message": {
            "type": "invitation",
            "status": "sent",
            "recipients": ["john@example.com"],
            ...
        }
    }
}

# After Responder Agent
{
    "final_response": "I've booked the meeting with John for tomorrow at 2pm and sent him an invitation.",
    "metadata": {
        "execution_time": 1.23,
        "metrics": {...}
    }
}
```

## Error Handling

### Error Aggregation

Errors are collected in `state["errors"]`:

```python
{
    "agent": "calendar_meeting_agent",
    "error": "Google Calendar API timeout",
    "error_type": "tool_error",
    "timestamp": "2024-01-15T10:30:00Z"
}
```

### Graceful Degradation

- If one agent fails, others continue
- Responder agent synthesizes response acknowledging partial failures
- Example: "I found your meetings but couldn't send the email. Would you like me to retry?"

### Fallback Mechanisms

1. **Orchestrator**: LLM classification → Keyword-based fallback
2. **General Agent**: If can't handle → Escalate to responder
3. **Responder**: LLM synthesis → Template-based fallback

## Monitoring and Observability

All agent executions are tracked with structured logging:

- **Agent execution times**: Per-agent performance metrics
- **Routing decisions**: Intent classification and routing choices
- **Tool executions**: Success/failure rates for tool calls
- **Errors**: Full error context and stack traces
- **Workflow completion**: Summary metrics for each workflow run

See `monitoring.py` for details.

## Conversation History

- Loads last **10-15 messages** from `Conversation` model
- Maintained in `state["conversation_history"]`
- Used by orchestrator for intent classification
- Used by responder for natural response synthesis

## API Integration

The workflow is integrated via `BossChatView`:

```python
POST /api/v1/agents/chat/boss/
{
    "message": "What meetings do I have today?",
    "conversation_id": "optional-uuid"
}

Response:
{
    "success": true,
    "response": "You have 3 meetings today...",
    "conversation_id": "uuid",
    "intent": "calendar_query",
    "tool_results": [...],
    "metadata": {
        "execution_time": 0.45
    }
}
```

## Key Design Principles

1. **Separation of Concerns**: Each agent has a single, well-defined responsibility
2. **State-Based Communication**: Agents communicate through shared state, not direct calls
3. **Conditional Routing**: Dynamic workflow based on agent outcomes
4. **Error Resilience**: Errors are tracked but don't stop the workflow
5. **Pure LLM Synthesis**: Responder agent uses pure LLM for natural responses
6. **Automatic Actions**: Invitations/notifications sent automatically when appropriate

## Migration from Old Architecture

The old architecture used:
- `BossCoordinator` → Replaced by `OrchestratorAgent` + LangGraph
- `BossChatAgent` → Replaced by 6 specialized agents
- Direct agent calls → Replaced by state-based workflow

**Benefits**:
- More flexible routing
- Better error handling
- Clearer agent responsibilities
- Easier to extend with new agents
- Better observability

## Future Extensions

New agents can be added by:
1. Creating agent class in `agents/langgraph/`
2. Adding node to graph in `graph.py`
3. Updating orchestrator intent classification
4. Adding routing logic

Example future agents:
- `analytics_agent`: Reports and insights
- `task_agent`: Todo and reminder management
- `research_agent`: Information gathering


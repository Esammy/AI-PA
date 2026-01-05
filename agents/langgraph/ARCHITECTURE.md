# LangGraph Boss Chat - Technical Architecture

## System Components

### Core Modules

1. **`state.py`**: State schema and management
   - `BossChatState` TypedDict definition
   - State initialization and validation
   - Error and tool result tracking helpers

2. **`graph.py`**: LangGraph workflow definition
   - `BossChatGraph` class
   - Node definitions
   - Conditional edge routing
   - Workflow execution

3. **`monitoring.py`**: Observability and metrics
   - `LangGraphMetrics` class
   - Execution time tracking
   - Structured logging

4. **Agent Modules**:
   - `orchestrator_agent.py`: Intent classification
   - `calendar_meeting_agent.py`: Calendar operations
   - `meeting_minutes_agent.py`: Transcript retrieval
   - `message_agent.py`: Email/message sending
   - `general_agent.py`: General queries
   - `responder_agent.py`: Response synthesis

## State Schema

```python
BossChatState = {
    # Input
    "user_message": str,                    # Required
    "conversation_history": List[Dict],     # Auto-loaded
    "conversation_id": Optional[str],       # Optional
    
    # Orchestration
    "intent": Optional[str],                # Set by orchestrator
    "next_agents": List[str],               # Set by orchestrator
    
    # Agent Outputs
    "agent_outputs": {
        "calendar_meeting": {...},
        "meeting_minutes": {...},
        "message": {...},
        "general": {...},
    },
    
    # Tool Results
    "tool_results": [
        {"tool": "calendar", "result": {...}},
        {"tool": "email", "result": {...}},
    ],
    
    # Output
    "final_response": Optional[str],        # Set by responder
    
    # Error Tracking
    "errors": [
        {
            "agent": "calendar_meeting_agent",
            "error": "API timeout",
            "error_type": "tool_error",
            "timestamp": "2024-01-15T10:30:00Z"
        }
    ],
    
    # Metadata
    "metadata": {
        "metrics": LangGraphMetrics,
        "execution_time": float,
        "tenant_id": str,
        ...
    }
}
```

## Workflow Graph Structure

```python
StateGraph(BossChatState)
    Entry: "orchestrator"
    
    Nodes:
        - orchestrator: OrchestratorAgent.run
        - calendar_meeting: CalendarMeetingAgent.run
        - meeting_minutes: MeetingMinutesAgent.run
        - message: MessageAgent.run
        - general: GeneralAgent.run
        - responder: ResponderAgent.run
    
    Edges:
        orchestrator → [conditional] → calendar_meeting | meeting_minutes | message | general | responder
        calendar_meeting → [conditional] → message | responder
        meeting_minutes → responder
        message → responder
        general → responder
        responder → END
```

## Agent Communication Pattern

Agents **never call each other directly**. All communication is through state:

```python
# ❌ WRONG: Direct agent calls
calendar_agent.run(state)
message_agent.run(state)  # Called directly

# ✅ CORRECT: State-based communication
state = calendar_agent.run(state)  # Updates state["agent_outputs"]["calendar_meeting"]
state = message_agent.run(state)   # Reads state["agent_outputs"]["calendar_meeting"]
```

## Conditional Routing Logic

### From Orchestrator

```python
def _route_from_orchestrator(state):
    next_agents = state["next_agents"]  # e.g., ["calendar_meeting_agent"]
    first_agent = next_agents[0]
    
    # Map to node name
    return agent_to_node[first_agent]  # e.g., "calendar_meeting"
```

### From Calendar Meeting Agent

```python
def _should_send_invitation_or_notification(state):
    calendar_output = state["agent_outputs"]["calendar_meeting"]
    
    if calendar_output["action"] == "book_event" and calendar_output["status"] == "success":
        if calendar_output.get("needs_invitation", True):
            return "message"  # Send invitation
    
    return "responder"  # Skip message agent
```

## Tool Integration

Agents wrap tools but don't replace them:

```python
class CalendarMeetingAgent:
    def __init__(self, tenant):
        self.tenant = tenant
        self.calendar_tool = None  # Lazy initialization
    
    def _get_calendar_tool(self):
        if self.calendar_tool is None:
            from tools.calendar_tool import CalendarTool
            self.calendar_tool = CalendarTool(tenant=self.tenant, access_level="boss")
        return self.calendar_tool
    
    def run(self, state):
        tool = self._get_calendar_tool()
        result = tool.list_today()  # Use tool directly
        # Process result and update state
```

## Error Handling Strategy

### Three Levels of Error Handling

1. **Agent Level**: Try-catch around agent execution
   ```python
   try:
       result = agent.run(state)
   except Exception as e:
       state = add_error_to_state(state, "agent_name", str(e), "execution_error")
       state["agent_outputs"]["agent_name"] = {"status": "failed", "error": str(e)}
   ```

2. **Tool Level**: Tools handle their own errors
   ```python
   result = tool.book_event(...)
   if not result.get("success"):
       # Tool already returned error, agent handles it
   ```

3. **Workflow Level**: Graph catches execution errors
   ```python
   try:
       final_state = graph.invoke(state)
   except Exception as e:
       # Set fallback response
       state["final_response"] = "I encountered an error..."
   ```

## Performance Considerations

### Caching

- Calendar queries cached for 30 seconds (in `CalendarTool`)
- Conversation history loaded once at start
- State passed by reference (efficient)

### Execution Time

- Typical workflow: 1-3 seconds
- Orchestrator: ~200-500ms
- Calendar operations: ~300-800ms
- LLM synthesis: ~500-1500ms

### Optimization Tips

1. Use lazy tool initialization
2. Cache conversation history
3. Minimize LLM calls (use keyword fallback when possible)
4. Batch tool operations when possible

## Testing Strategy

### Unit Tests

- Test each agent in isolation
- Mock tools and LLM calls
- Test state transitions

### Integration Tests

- Test full workflow end-to-end
- Test conditional routing
- Test error scenarios
- Test state persistence

### Test Files

- `tests/test_langgraph_workflow.py`: Full workflow tests

## Deployment Considerations

### Environment Variables

- `USE_LANGGRAPH_BOSS_CHAT`: Not needed (always enabled)
- LLM provider settings: Required for all agents

### Database

- Uses existing `Conversation` model
- No new tables required
- State stored in memory (not persisted)

### Monitoring

- All metrics logged to `agents.langgraph` logger
- Structured JSON logs for aggregation
- Execution times tracked per agent

## Troubleshooting

### Common Issues

1. **State validation errors**: Check required fields in `initialize_state()`
2. **Routing loops**: Ensure all paths eventually reach `responder`
3. **Tool errors**: Check tool permissions and API connections
4. **LLM timeouts**: Check LLM provider configuration

### Debug Logging

Enable DEBUG logging for `agents.langgraph`:

```python
LOGGING = {
    'loggers': {
        'agents.langgraph': {
            'level': 'DEBUG',
        }
    }
}
```

## Extension Guide

### Adding a New Agent

1. Create agent class:
```python
# agents/langgraph/new_agent.py
class NewAgent:
    def __init__(self, tenant):
        self.tenant = tenant
    
    def run(self, state: BossChatState) -> BossChatState:
        # Agent logic
        state["agent_outputs"]["new_agent"] = {...}
        return state
```

2. Add to graph:
```python
# graph.py
self.new_agent = NewAgent(tenant)
workflow.add_node("new_agent", self.new_agent.run)
```

3. Update orchestrator:
```python
# orchestrator_agent.py
# Add intent classification for new agent
# Add to agent_to_node mapping
```

4. Add routing:
```python
# graph.py
# Add conditional edge or direct edge
workflow.add_edge("new_agent", "responder")
```


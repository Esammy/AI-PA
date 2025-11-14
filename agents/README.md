# Orchestrator Agent

The Orchestrator is the central coordinator for all agents in the AI Executive Assistant Platform. It uses LangGraph to manage state and coordinate workflows.

## Architecture

The Orchestrator follows a **hub-and-spoke pattern** where:
- All agents report to the Orchestrator
- The Orchestrator makes decisions about which agents to invoke
- State is managed through LangGraph state machine
- All executions are logged to the database

## Workflow States

The LangGraph workflow has the following states:

1. **INGESTION** → Receives structured input from Ingestion Agent
2. **PLANNING** → Uses LLM to analyze input and create action plan
3. **ACTION** → Executes planned actions using appropriate agents
4. **REPORTING** → Logs execution and prepares summary
5. **COMPLETE** → Workflow finished

## State Structure

```python
{
    "request_id": "uuid",
    "tenant_id": "tenant-uuid",
    "input_data": {...},  # Structured input
    "channel": "webhook",  # Source channel
    "plan": {...},  # LLM-generated plan
    "selected_agents": ["voice_agent", "calendar_agent"],
    "agent_results": {...},  # Results from each agent
    "status": "completed",
    "error": None,
    "started_at": datetime,
    "completed_at": datetime,
}
```

## Usage

### Trigger Orchestrator

**POST** `/api/v1/agents/trigger/`

**Headers:**
```
Authorization: Bearer <access_token>
Content-Type: application/json
```

**Body:**
```json
{
    "input_data": {
        "message": "User wants to schedule a meeting tomorrow at 2pm",
        "contact_phone": "+1234567890",
        "contact_email": "user@example.com"
    },
    "channel": "webhook"
}
```

**Response:**
```json
{
    "success": true,
    "request_id": "uuid-here",
    "status": "completed",
    "plan": {
        "agents": ["calendar_agent", "email_agent"],
        "actions": {
            "calendar_agent": "Check availability and book meeting",
            "email_agent": "Send confirmation email"
        },
        "reasoning": "User requested meeting scheduling"
    },
    "agent_results": {
        "calendar_agent": {
            "success": true,
            "message": "Meeting scheduled successfully"
        },
        "email_agent": {
            "success": true,
            "message": "Confirmation email sent"
        }
    }
}
```

### Check Status

**GET** `/api/v1/agents/status/`

**Headers:**
```
Authorization: Bearer <access_token>
```

**Response:**
```json
{
    "orchestrator_status": "active",
    "recent_executions": [
        {
            "id": "uuid",
            "name": "Orchestration: request-id",
            "status": "completed",
            "correlation_id": "request-id",
            "started_at": "2024-01-01T12:00:00Z",
            "completed_at": "2024-01-01T12:00:05Z",
            "duration_seconds": 5.2
        }
    ],
    "total_executions": 42
}
```

## How It Works

### 1. Planning Phase

The Orchestrator uses an LLM to analyze the input and determine:
- Which agents should be invoked
- What actions each agent should take
- The order of execution

The LLM receives:
- Input data from the Ingestion Agent
- Channel information
- List of available agents

### 2. Action Phase

Based on the plan, the Orchestrator:
- Executes each selected agent in sequence
- Collects results from each agent
- Handles errors gracefully

### 3. Reporting Phase

After execution:
- Logs the entire workflow to `AgentExecution` model
- Records all agent results
- Updates status

## Integration with Other Agents

The Orchestrator will integrate with:

- **Ingestion Agent**: Receives structured input
- **Voice Agent**: For outbound calls
- **Calendar Agent**: For scheduling
- **Email Agent**: For sending emails
- **Context Agent**: For retrieving preferences (Phase 2)
- **Reporting Agent**: For notifications (Phase 2)

## Error Handling

- If planning fails, workflow stops with error
- If an agent fails, other agents continue
- All errors are logged to `AgentExecution` model
- Retry logic can be added (Phase 2)

## State Persistence

Currently, state is managed in-memory during execution. For Phase 2:
- Redis will be used for state persistence
- State snapshots will be stored for debugging
- Workflow replay will be supported

## Testing

### Example Request

```bash
curl -X POST http://localhost:8000/api/v1/agents/trigger/ \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "input_data": {
      "message": "Schedule a meeting",
      "phone": "+1234567890"
    },
    "channel": "webhook"
  }'
```

## Next Steps

- [ ] Implement actual agent executions (currently placeholders)
- [ ] Add Redis state persistence
- [ ] Add retry logic
- [ ] Add workflow replay/debugging
- [ ] Integrate with Context Agent for preferences
- [ ] Add streaming support for long-running workflows


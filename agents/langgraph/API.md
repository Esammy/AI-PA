# LangGraph Boss Chat API Documentation

## Endpoint

```
POST /api/v1/agents/chat/boss/
POST /api/chat/boss/
```

## Authentication

Requires JWT authentication via `Authorization` header:
```
Authorization: Bearer <jwt_token>
```

User must be tenant owner or admin.

## Request

### Headers

```
Content-Type: application/json
Authorization: Bearer <jwt_token>
```

### Body

```json
{
    "message": "What meetings do I have today?",
    "conversation_id": "optional-uuid-string"
}
```

**Fields**:
- `message` (required): User's message/query
- `conversation_id` (optional): UUID of existing conversation for context

## Response

### Success Response (200 OK)

```json
{
    "success": true,
    "response": "You have 3 meetings today: Team Standup at 10am, Client Call at 2pm, and Review at 4pm.",
    "conversation_id": "uuid-string",
    "intent": "calendar_query",
    "tool_results": [
        {
            "tool": "calendar",
            "result": {
                "success": true,
                "events": [...]
            }
        }
    ],
    "metadata": {
        "execution_time": 0.45,
        "agents_executed": ["calendar_meeting_agent"]
    },
    "errors": null
}
```

### Error Response (400/500)

```json
{
    "success": false,
    "error": "Error message",
    "message": "Failed to process chat message"
}
```

## Response Fields

- `success` (boolean): Whether request succeeded
- `response` (string): Final response text to user
- `conversation_id` (string): Conversation UUID (new or existing)
- `intent` (string): Classified intent (e.g., "calendar_query", "book_meeting")
- `tool_results` (array): Results from tool executions
- `metadata` (object): Execution metadata
  - `execution_time` (float): Total execution time in seconds
  - `agents_executed` (array): List of agents that executed
- `errors` (array|null): List of errors if any occurred

## Example Requests

### Calendar Query

```bash
curl -X POST https://api.example.com/api/chat/boss/ \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What meetings do I have today?"
  }'
```

### Book Meeting

```bash
curl -X POST https://api.example.com/api/chat/boss/ \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Book a meeting with John Doe (john@example.com) tomorrow at 2pm to discuss the project",
    "conversation_id": "existing-conversation-uuid"
  }'
```

### Get Meeting Transcript

```bash
curl -X POST https://api.example.com/api/chat/boss/ \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Show me the action items from yesterday's standup meeting"
  }'
```

### Send Email

```bash
curl -X POST https://api.example.com/api/chat/boss/ \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Send an email to sarah@example.com about the project update"
  }'
```

## Supported Intents

The system supports the following intents:

1. **calendar_query**: Questions about calendar/schedule
   - "What meetings do I have today?"
   - "Am I free tomorrow at 2pm?"
   - "Show me my schedule for next week"

2. **book_meeting**: Request to book a meeting
   - "Book a meeting with John tomorrow at 2pm"
   - "Schedule a call with Sarah next Monday"

3. **update_meeting**: Request to update a meeting
   - "Move Monday's meeting to Tuesday"
   - "Change tomorrow's 3pm meeting to 4pm"

4. **delete_meeting**: Request to delete a meeting
   - "Cancel tomorrow's 3pm meeting"
   - "Delete the meeting with John"

5. **meeting_transcript**: Questions about meeting transcripts
   - "Show me the transcript from yesterday's standup"
   - "What were the action items from this morning's meeting?"

6. **send_email**: Standalone email request
   - "Send an email to john@example.com about the project"

7. **greeting**: Greetings and acknowledgments
   - "Hi", "Hello", "Thanks"

8. **general**: General queries
   - "What can you do?"
   - "How are you?"

## Automatic Actions

The system automatically performs these actions:

1. **Invitations**: When a meeting is booked successfully, invitations are automatically sent to all attendees
2. **Update Notifications**: When a meeting is updated, notifications are sent to attendees
3. **Cancellation Notices**: When a meeting is deleted, cancellation notices are sent

These happen automatically - no need to explicitly request them.

## Error Handling

Errors are handled gracefully:

- **Partial Failures**: If some operations succeed and others fail, the response acknowledges both
- **Tool Errors**: Tool execution errors are logged and included in response
- **LLM Errors**: Fallback to keyword-based classification if LLM fails
- **Network Errors**: Retries and fallbacks where appropriate

## Rate Limiting

Currently no rate limiting on boss chat endpoint (authentication required).

## Conversation Context

If `conversation_id` is provided:
- Last 10-15 messages are loaded for context
- Intent classification considers conversation history
- Response synthesis maintains conversation continuity

If `conversation_id` is not provided:
- New conversation is created
- No history context available
- Still works for single-turn requests

## Response Time

Typical response times:
- Simple queries: 0.5-1.5 seconds
- Calendar operations: 1-2 seconds
- Meeting booking: 1.5-3 seconds
- Complex multi-agent workflows: 2-4 seconds

## Monitoring

All requests are logged with:
- Execution time per agent
- Routing decisions
- Tool execution results
- Errors and exceptions

Logs are available in structured JSON format for aggregation and analysis.

